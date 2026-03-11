#!/usr/bin/env python3
"""Traktor NML to RekordBox XML converter (proof of concept).

Converts a Traktor collection.nml file to a RekordBox-compatible XML file
that can be imported via File > Import > Import Playlist/Collection.

Converts: metadata, BPM, musical key, beat grids, cue points, loops, playlists.
"""

import argparse
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

# Traktor MUSICAL_KEY VALUE (0-23) → RekordBox Tonality string
# 0-11 = major keys chromatically from C, 12-23 = minor keys chromatically from C
TRAKTOR_KEY_MAP = {
    0: "C", 1: "Db", 2: "D", 3: "Eb", 4: "E", 5: "F",
    6: "Gb", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B",
    12: "Cm", 13: "C#m", 14: "Dm", 15: "Ebm", 16: "Em", 17: "Fm",
    18: "F#m", 19: "Gm", 20: "G#m", 21: "Am", 22: "Bbm", 23: "Bm",
}

KIND_MAP = {
    ".mp3": "MP3 File",
    ".aiff": "AIFF File",
    ".aif": "AIFF File",
    ".wav": "WAV File",
    ".flac": "FLAC File",
    ".m4a": "M4A File",
    ".ogg": "OGG File",
}

# Traktor and RekordBox decode MP3 frames differently, causing a ~26ms beat grid offset
MP3_GRID_OFFSET_SEC = 0.026


def traktor_path_to_filepath(location):
    """Convert Traktor LOCATION element to a filesystem path.

    Traktor stores paths as DIR="/:Users/:richard/:Music/:" FILE="track.aiff"
    with /: as the path separator.
    """
    dir_attr = location.get("DIR", "")
    file_attr = location.get("FILE", "")
    path = dir_attr.replace("/:", "/")
    return path + file_attr


def filepath_to_rekordbox_uri(filepath):
    """Convert a filesystem path to a RekordBox file:// URI."""
    parts = filepath.split("/")
    encoded = "/".join(quote(part, safe="") for part in parts)
    return f"file://localhost{encoded}"


def traktor_primary_key(location):
    """Build the primary key used in Traktor playlist references (VOLUME + DIR + FILE)."""
    volume = location.get("VOLUME", "")
    dir_attr = location.get("DIR", "")
    file_attr = location.get("FILE", "")
    return volume + dir_attr + file_attr


def format_traktor_date(date_str):
    """Convert Traktor date 'YYYY/M/D' to RekordBox date 'YYYY-MM-DD'."""
    if not date_str:
        return ""
    parts = date_str.split("/")
    if len(parts) == 3:
        return f"{parts[0]}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return date_str


def quantize_rating(ranking):
    """Convert Traktor ranking (0-255) to RekordBox rating (0/51/102/153/204/255)."""
    if ranking <= 0:
        return 0
    steps = [0, 51, 102, 153, 204, 255]
    return min(steps, key=lambda s: abs(s - ranking))


def convert_track(entry, track_id):
    """Convert a Traktor ENTRY to a RekordBox TRACK element.

    Returns (track_element, primary_key) or (None, None) if conversion fails.
    """
    location = entry.find("LOCATION")
    if location is None:
        return None, None

    filepath = traktor_path_to_filepath(location)
    filename = location.get("FILE", "")
    primary_key = traktor_primary_key(location)
    ext = os.path.splitext(filename)[1].lower()
    mp3 = ext == ".mp3"

    track = ET.Element("TRACK")
    track.set("TrackID", str(track_id))
    track.set("Name", entry.get("TITLE", ""))
    track.set("Artist", entry.get("ARTIST", ""))
    track.set("Location", filepath_to_rekordbox_uri(filepath))
    track.set("Kind", KIND_MAP.get(ext, "Audio File"))

    # Album
    album = entry.find("ALBUM")
    if album is not None:
        if album.get("TITLE"):
            track.set("Album", album.get("TITLE"))
        if album.get("TRACK"):
            track.set("TrackNumber", album.get("TRACK"))

    # INFO metadata
    info = entry.find("INFO")
    if info is not None:
        for nml_attr, rb_attr in [
            ("GENRE", "Genre"),
            ("LABEL", "Label"),
            ("COMMENT", "Comments"),
            ("PLAYCOUNT", "PlayCount"),
        ]:
            val = info.get(nml_attr)
            if val:
                track.set(rb_attr, val)

        # Duration - prefer PLAYTIME_FLOAT for accuracy, fall back to PLAYTIME
        playtime = info.get("PLAYTIME_FLOAT") or info.get("PLAYTIME")
        if playtime:
            track.set("TotalTime", str(int(float(playtime))))

        # Bitrate: Traktor stores bps, RekordBox expects kbps
        bitrate = info.get("BITRATE")
        if bitrate:
            track.set("BitRate", str(int(bitrate) // 1000))

        # File size: Traktor stores KB, RekordBox expects bytes
        filesize = info.get("FILESIZE")
        if filesize:
            track.set("Size", str(int(filesize) * 1024))

        # Dates
        import_date = format_traktor_date(info.get("IMPORT_DATE"))
        if import_date:
            track.set("DateAdded", import_date)

        last_played = format_traktor_date(info.get("LAST_PLAYED"))
        if last_played:
            track.set("LastPlayed", last_played)

        release_date = info.get("RELEASE_DATE", "")
        if release_date:
            track.set("Year", release_date.split("/")[0])

        # Rating
        ranking = info.get("RANKING")
        if ranking:
            track.set("Rating", str(quantize_rating(int(ranking))))

    # BPM
    tempo = entry.find("TEMPO")
    if tempo is not None:
        bpm = tempo.get("BPM")
        if bpm:
            track.set("AverageBpm", f"{float(bpm):.2f}")

    # Musical key
    musical_key = entry.find("MUSICAL_KEY")
    if musical_key is not None:
        key_val = int(musical_key.get("VALUE", "-1"))
        if key_val in TRAKTOR_KEY_MAP:
            track.set("Tonality", TRAKTOR_KEY_MAP[key_val])

    # Cue points and beat grid
    grid_start_sec = None

    for cue in entry.findall("CUE_V2"):
        cue_type = int(cue.get("TYPE", "-1"))
        start_ms = float(cue.get("START", "0"))
        start_sec = start_ms / 1000.0
        hotcue = int(cue.get("HOTCUE", "-1"))

        # Grid marker → will become TEMPO element (not a POSITION_MARK)
        if cue_type == 4:
            grid_start_sec = start_sec
            if mp3:
                grid_start_sec += MP3_GRID_OFFSET_SEC
            continue

        # Cue point
        if cue_type == 0:
            mark = ET.SubElement(track, "POSITION_MARK")
            mark.set("Name", cue.get("NAME", ""))
            mark.set("Type", "0")
            mark.set("Start", f"{start_sec:.3f}")
            mark.set("Num", str(hotcue) if hotcue >= 0 else "-1")
            if hotcue >= 0:
                mark.set("Red", "40")
                mark.set("Green", "226")
                mark.set("Blue", "20")

        # Loop
        elif cue_type == 5:
            len_ms = float(cue.get("LEN", "0"))
            mark = ET.SubElement(track, "POSITION_MARK")
            mark.set("Name", cue.get("NAME", ""))
            mark.set("Type", "4")
            mark.set("Start", f"{start_sec:.3f}")
            mark.set("End", f"{(start_ms + len_ms) / 1000.0:.3f}")
            mark.set("Num", str(hotcue) if hotcue >= 0 else "-1")
            if hotcue >= 0:
                mark.set("Red", "255")
                mark.set("Green", "165")
                mark.set("Blue", "0")

        # Fade-in (1), Fade-out (2), Load (3) → generic cue
        elif cue_type in (1, 2, 3):
            mark = ET.SubElement(track, "POSITION_MARK")
            mark.set("Name", cue.get("NAME", ""))
            mark.set("Type", "0")
            mark.set("Start", f"{start_sec:.3f}")
            mark.set("Num", str(hotcue) if hotcue >= 0 else "-1")

    # Beat grid: combine grid cue start position with TEMPO BPM
    if grid_start_sec is not None and tempo is not None:
        bpm = tempo.get("BPM")
        if bpm:
            tempo_elem = ET.SubElement(track, "TEMPO")
            tempo_elem.set("Inizio", f"{grid_start_sec:.6f}")
            tempo_elem.set("Bpm", f"{float(bpm):.2f}")
            tempo_elem.set("Metro", "4/4")
            tempo_elem.set("Battito", "1")

    return track, primary_key


def convert_playlist_node(traktor_node, rb_parent, track_id_map):
    """Recursively convert Traktor playlist nodes to RekordBox NODE elements."""
    node_type = traktor_node.get("TYPE", "")
    name = traktor_node.get("NAME", "")

    if node_type == "SMARTLIST":
        return 0

    if node_type == "FOLDER":
        subnodes = traktor_node.find("SUBNODES")
        if subnodes is None:
            return 0

        if name == "$ROOT":
            count = 0
            for child in subnodes.findall("NODE"):
                count += convert_playlist_node(child, rb_parent, track_id_map)
            return count

        folder = ET.SubElement(rb_parent, "NODE")
        folder.set("Type", "0")
        folder.set("Name", name)
        child_count = 0
        for child in subnodes.findall("NODE"):
            child_count += convert_playlist_node(child, folder, track_id_map)
        folder.set("Count", str(child_count))
        return 1

    if node_type == "PLAYLIST":
        # Skip system playlists
        if name.startswith("_"):
            return 0

        playlist_elem = traktor_node.find("PLAYLIST")
        if playlist_elem is None:
            return 0

        rb_playlist = ET.SubElement(rb_parent, "NODE")
        rb_playlist.set("Type", "1")
        rb_playlist.set("Name", name)
        rb_playlist.set("KeyType", "0")

        entry_count = 0
        skipped = 0
        for entry in playlist_elem.findall("ENTRY"):
            pk = entry.find("PRIMARYKEY")
            if pk is None:
                continue
            key = pk.get("KEY", "")
            track_id = track_id_map.get(key)
            if track_id is not None:
                track_ref = ET.SubElement(rb_playlist, "TRACK")
                track_ref.set("Key", str(track_id))
                entry_count += 1
            else:
                skipped += 1

        rb_playlist.set("Entries", str(entry_count))
        if skipped > 0:
            print(f"  Warning: playlist '{name}' - {skipped} tracks not found in collection")
        return 1

    return 0


def convert(nml_path, output_path):
    """Convert a Traktor NML collection to RekordBox XML."""
    print(f"Parsing: {nml_path}")
    tree = ET.parse(nml_path)
    root = tree.getroot()

    # RekordBox XML root
    dj_playlists = ET.Element("DJ_PLAYLISTS")
    dj_playlists.set("Version", "1.0.0")

    product = ET.SubElement(dj_playlists, "PRODUCT")
    product.set("Name", "rekordbox")
    product.set("Version", "7.0.0")
    product.set("Company", "AlphaTheta")

    collection = ET.SubElement(dj_playlists, "COLLECTION")

    # Convert tracks
    traktor_collection = root.find("COLLECTION")
    if traktor_collection is None:
        print("Error: No COLLECTION found in NML file")
        sys.exit(1)

    track_id_map = {}  # traktor primary_key → rekordbox TrackID
    track_id = 1
    skipped = 0

    for entry in traktor_collection.findall("ENTRY"):
        track, primary_key = convert_track(entry, track_id)
        if track is not None and primary_key is not None:
            collection.append(track)
            track_id_map[primary_key] = track_id
            track_id += 1
        else:
            skipped += 1

    total_tracks = track_id - 1
    collection.set("Entries", str(total_tracks))
    print(f"Tracks: {total_tracks} converted" + (f", {skipped} skipped" if skipped else ""))

    # Convert playlists
    playlists_elem = ET.SubElement(dj_playlists, "PLAYLISTS")
    rb_root = ET.SubElement(playlists_elem, "NODE")
    rb_root.set("Type", "0")
    rb_root.set("Name", "ROOT")

    traktor_playlists = root.find("PLAYLISTS")
    if traktor_playlists is not None:
        traktor_root = traktor_playlists.find("NODE")
        if traktor_root is not None:
            convert_playlist_node(traktor_root, rb_root, track_id_map)

    rb_root.set("Count", str(len(rb_root)))

    playlist_count = sum(1 for n in rb_root.iter("NODE") if n.get("Type") == "1")
    print(f"Playlists: {playlist_count} converted")

    # Write output
    ET.indent(dj_playlists)
    out_tree = ET.ElementTree(dj_playlists)
    out_tree.write(output_path, encoding="UTF-8", xml_declaration=True)
    print(f"Output: {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Convert Traktor NML collection to RekordBox XML"
    )
    parser.add_argument("input", help="Path to Traktor collection.nml file")
    parser.add_argument(
        "-o", "--output",
        help="Output path (default: <input>_rekordbox.xml)",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: file not found: {input_path}")
        sys.exit(1)

    output_path = args.output or str(input_path.with_name(input_path.stem + "_rekordbox.xml"))
    convert(str(input_path), output_path)


if __name__ == "__main__":
    main()
