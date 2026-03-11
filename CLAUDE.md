# DJ Library Conversion

Converts Traktor (Native Instruments) DJ library to RekordBox (AlphaTheta/Pioneer DJ) format.
User manages music in Traktor v3, performs live on Pioneer CDJs via RekordBox v7.

## Project Structure

- `convert.py` — POC converter script (no external dependencies, Python 3.9+ stdlib only)
- `data/sample_traktor_collection.nml` — Sample Traktor library (189 tracks, 8 playlists)
- `data/sample_traktor_collection_rekordbox.xml` — Generated RekordBox XML output

## Traktor NML Format

- XML format, root element `<NML VERSION="19">`
- `<COLLECTION>` contains `<ENTRY>` elements (tracks)
- Track metadata: `ENTRY/@TITLE`, `@ARTIST`, `ALBUM/@TITLE`, `INFO/@GENRE`, `@LABEL`, `@COMMENT`, `@PLAYTIME`, `@BITRATE` (bps), `@FILESIZE` (KB)
- BPM: `TEMPO/@BPM` (float), `@BPM_QUALITY`
- Musical key: `MUSICAL_KEY/@VALUE` (integer 0-23, chromatic from C; 0-11=major, 12-23=minor)
- File paths: `LOCATION/@DIR` uses `/:` separators, `@FILE` is filename, `@VOLUME` is disk name
- Cue points: `CUE_V2` with `@TYPE` (0=cue, 1=fade-in, 2=fade-out, 3=load, 4=grid, 5=loop), `@START` in **milliseconds**, `@LEN` in ms, `@HOTCUE` (0-7, or -1)
- Playlists: `NODE TYPE="FOLDER|PLAYLIST|SMARTLIST"`, entries via `PRIMARYKEY/@KEY` = VOLUME+DIR+FILE
- Dates: `YYYY/M/D` format

## RekordBox XML Format

- Root: `<DJ_PLAYLISTS Version="1.0.0">`
- Stable across RekordBox v5, v6, v7. Import via File > Import > Import Playlist/Collection
- `<COLLECTION>` contains `<TRACK>` elements with all metadata as attributes
- File paths: `@Location` = URL-encoded `file://localhost/path/to/file.mp3`
- Cue points: `<POSITION_MARK>` with `@Type` (0=cue, 4=loop), `@Start`/`@End` in **seconds**, `@Num` (-1=memory cue, 0-7=hot cues A-H), `@Red/@Green/@Blue` for hot cue colors
- Beat grid: `<TEMPO Inizio="seconds" Bpm="float" Metro="4/4" Battito="1"/>`
- Playlists: `<NODE Type="0">` = folder, `<NODE Type="1">` = playlist, tracks referenced by `<TRACK Key="TrackID"/>`
- Key: `@Tonality` uses standard musical notation strings ("Am", "C", "F#m", "Bb")
- Rating: discrete values 0, 51, 102, 153, 204, 255 (0-5 stars)
- Dates: `YYYY-MM-DD` format

## Key Conversion Details

### Cue positions: Traktor ms → RekordBox seconds (divide by 1000)
### MP3 beat grid offset: +26ms (0.026s) — Traktor/RekordBox decode MP3 frames differently. Does NOT apply to WAV/AIFF/FLAC.
### Musical key: Traktor integer 0-23 → standard notation (see TRAKTOR_KEY_MAP in convert.py)
### File paths: `/:` separated DIR+FILE → URL-encoded `file://localhost/...` URI

## RekordBox XML Import Gotchas

- **Tracks already in RekordBox collection are NOT updated on reimport** (long-standing bug). Must delete from RekordBox first to reimport with updated metadata.
- Playlist name collisions create duplicates (not merged).
- Smartlists not supported in XML format.
- Memory cue colors not preserved (only hot cue RGB).
- No waveforms, artwork, or active loop state in XML.

## Python Libraries for Future Use

### pyrekordbox (`pip install pyrekordbox`)
- GitHub: https://github.com/dylanljones/pyrekordbox
- MIT licensed, supports RekordBox 5.x, 6.x, 7.x
- Reads/writes RekordBox XML files AND the encrypted master.db (SQLite/SQLCipher)
- Also handles ANLZ analysis files, MySettings, Device Library Plus
- Writing directly to master.db could bypass the XML reimport limitation (tracks would actually update)
- Key API: `from pyrekordbox.rbxml import RekordboxXml`

### traktor-nml-utils (`pip install traktor-nml-utils`)
- GitHub: https://github.com/wolkenarchitekt/traktor-nml-utils
- Parses/modifies Traktor NML files with auto-generated Python dataclasses from XSD schema
- Supports Traktor 2.x and 3.x

### dj-data-converter (Clojure, reference implementation)
- GitHub: https://github.com/digital-dj-tools/dj-data-converter
- Does Traktor NML → RekordBox XML conversion
- Fork with key/label/color support: https://github.com/axeldelafosse/dj-data-converter
- Useful as a reference for edge cases and field mappings

## Future Enhancements

- Use pyrekordbox to write directly to RekordBox master.db (bypass XML import update limitation)
- Diff/incremental export (only new/changed tracks)
- Smarter playlist merge (avoid duplicates)
- Configurable hot cue color mapping
- Validation/dry-run mode
- Handle Traktor track colors → RekordBox track colors
