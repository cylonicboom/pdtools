# Goldeneye ROM Support for `pdt rom`

## Overview

This document describes the implementation of Goldeneye 007 ROM support for the `pdt rom` tool, including file extraction, listing, and **symbol-based address resolution** for ROM patching.

## Key Features

1. **File Extraction**: Extract compressed files from Goldeneye ROMs
2. **File Listing**: Display ROM contents with real filenames (for vanilla) or scanned files (for patches)
3. **Symbol Extraction**: Extract function/variable symbols from ELF builds for address lookup
4. **Symbol-Based Scanning**: Use symbol files to name scanned files in patched ROMs
5. **Vanilla vs Patched Detection**: Auto-detect and handle both vanilla and patched ROMs

## Symbol Extraction System

### Background: Mouse Injector Approach

The original Perfect Dark mouse injector used a JSON-based symbol system:
- `pd.json`: 10,205 entries mapping RAM addresses to function/variable names from PD decomp
- `mi.json`: 86 specific mouse injector addresses
- These were used to calculate address literals when building patches

### New ELF-Based Approach

Instead of maintaining separate JSON files, we extract symbols directly from decomp ELF builds:

```bash
# Build vanilla Goldeneye
cd ~/src/goldeneye && make

# Extract all symbols to JSON
pdt ge-symbols build/u/ge007.u.elf -o ge_symbols.json

# Use symbols when scanning patched ROMs
pdt rom scan patched_ge.z64 --symbols ge_symbols.json -o filetable.json
```

### Why This Works

Most Goldeneye mods:
- Don't change the decomp code (just add assets/textures)
- Keep vanilla code at same addresses
- Only modify ROM file layout, not code segments

This means vanilla symbol addresses remain valid in patched ROMs, allowing us to:
1. Reference functions by name instead of hardcoded offsets
2. Name scanned files based on containing symbols
3. Validate patches by checking symbol presence

## Goals

1. Support file listing and extraction from Goldeneye ROMs
2. Handle both vanilla and patched ROMs
3. Maintain compatibility with existing Perfect Dark ROM tools
4. Use optional metadata files for patched ROMs
5. Implement scanning/detection fallback for unknown ROM structures

## ROM Structure Comparison

### Perfect Dark
- **File Table**: Embedded in compressed data segment at known offsets
- **Structure**: Array of u32 ROM offsets + name table at end
- **Compression**: `0x1173` header + 3-byte size prefix + zlib data
- **Variants**: 6 variants with different segment offsets

### Goldeneye
- **File Table**: Multiple specialized tables at hardcoded ROM addresses
- **Structure**: Count + array of entries (varying formats per table type)
- **Compression**: `0x1172` header (no size prefix) + raw zlib data
- **Tables**: Backgrounds, characters, music, images (each with own format)

## TLB Address Translation

Both games use TLB (Translation Lookaside Buffer) mapping to convert between RAM and ROM addresses.

### Goldeneye TLB Mappings
From `70000400 - NGEE.txt` and linker analysis:

```python
# Base TLB entry establishes 70000000-70400000 virtual space
# Key mappings:
RAM_TO_ROM_BASE = {
    0x70000000: 0x00001000,  # Code segment (-0xC00 offset)
    0x80020D90: 0x00021990,  # Main compressed block
    0x70200000: 0x00033590,  # RareZip decompression code
    0x7F000000: 0x00034B30,  # TLB-managed segment (2KB chunks)
}

# Formula for 70- addresses:
rom_offset = ram_address - 0x70000000 + 0x1000

# Formula for 80- addresses (varies by segment):
# Must check specific table locations documented in rom-address-table.txt
```

### Perfect Dark TLB Mappings
Similar structure but different base offsets (to be documented from PD sources).

## File Table Locations (Goldeneye NTSC-Final)

From `rom-address-table.txt`:

| Table Type | ROM Offset | RAM Address | Entry Count | Entry Format |
|------------|-----------|-------------|-------------|--------------|
| Backgrounds | `0x438660` | `0x80058da0` | 37 | 12 bytes: `[name_ptr, rom_offset, flags]` |
| Characters | `0x6ecb90` | `0x800590a8` | ~64 | 12 bytes: `[name_ptr, rom_offset, flags]` |
| Music | `0x419794` | `0x802d1c14` | 63 | 8 bytes: `[cmp_offset, size_decomp, size_cmp]` |
| Images | In-code | In g_Textures | ~2700 | Compiled array with metadata only |

### Table Entry Formats

**Background/Character Tables:**
```c
struct table_entry {
    u32 unknown;        // 0x00: purpose unclear
    u32 ram_pointer;    // 0x04: pointer in RAM to data
    u32 rom_offset;     // 0x08: actual ROM file location
};
```

**Music Table:**
```c
struct music_entry {
    u32 compressed_offset;      // 0x00: offset from table base
    u16 decompressed_size;      // 0x04
    u16 compressed_size;        // 0x06
};
```

## Implementation Design

### Phase 1: ROM Detection & Metadata

```python
class GEROMDriver:
    """Goldeneye ROM file extraction driver"""
    
    # Vanilla table locations (NTSC-Final)
    TABLE_OFFSETS = {
        'backgrounds': 0x438660,
        'characters': 0x6ecb90,
        'music': 0x419794,
    }
    
    def __init__(self, rom_path):
        self.rom_path = Path(rom_path)
        self.rom_data = None
        self.metadata = None
        
        # Try loading optional metadata
        metadata_path = self.rom_path.parent / "filetable.json"
        if metadata_path.exists():
            self.metadata = self._load_metadata(metadata_path)
        
        self._load_rom()
        self._detect_variant()
```

### Phase 2: Table Validation

```python
def validate_table(self, table_type, offset):
    """Validate that offset points to a valid file table"""
    
    # Read first few entries
    entries = self._read_table_entries(offset, count=5)
    
    # Check for ascending ROM addresses
    rom_offsets = [e['rom_offset'] for e in entries]
    if rom_offsets != sorted(rom_offsets):
        return False
    
    # Check if addresses point to valid ROM regions
    for addr in rom_offsets:
        if addr >= len(self.rom_data):
            return False
        
        # Check for compression header
        header = struct.unpack('>H', self.rom_data[addr:addr+2])[0]
        if header not in [0x1172, 0x0000]:  # compressed or uncompressed
            return False
    
    return True
```

### Phase 3: Fallback Scanning

```python
def scan_for_tables(self):
    """Scan ROM for file table patterns when validation fails"""
    
    candidates = []
    
    # Search for sequences of ascending 32-bit values
    for offset in range(0, len(self.rom_data) - 48, 4):
        # Read 4 potential table entries
        values = struct.unpack('>12I', self.rom_data[offset:offset+48])
        
        # Check pattern: [?, ram_ptr, rom_off] x 4
        rom_offsets = values[2::3]  # Every 3rd value starting at 2
        
        if self._looks_like_table(rom_offsets):
            candidates.append({
                'offset': offset,
                'confidence': self._score_table(rom_offsets)
            })
    
    return sorted(candidates, key=lambda x: x['confidence'], reverse=True)
```

### Phase 4: Decompression

```python
def decompress_file(self, rom_offset):
    """Decompress file at ROM offset"""
    
    # Check compression header
    header = struct.unpack('>H', self.rom_data[rom_offset:rom_offset+2])[0]
    
    if header == 0x1172:
        # Goldeneye compression: no size prefix, just zlib data
        return zlib.decompress(self.rom_data[rom_offset+2:], wbits=-15)
    elif header == 0x1173:
        # Perfect Dark compression: 3-byte size + zlib data
        size = struct.unpack('>I', b'\x00' + self.rom_data[rom_offset+2:rom_offset+5])[0]
        return zlib.decompress(self.rom_data[rom_offset+5:rom_offset+5+size], wbits=-15)
    else:
        # Uncompressed
        # Need to determine size from table or scan
        return self._extract_uncompressed(rom_offset)
```

## Extended filetable.json Spec

```json
{
  "format_version": "2.0",
  "rom_info": {
    "type": "goldeneye",
    "variant": "ntsc-final",
    "base_rom_sha1": "abe01e4aeb033b6c0836819f549c791b26cfde83"
  },
  "tlb_mappings": {
    "code_segment": {
      "ram_base": "0x70000000",
      "rom_base": "0x00001000",
      "offset": -3072
    }
  },
  "table_locations": {
    "backgrounds": {
      "rom_offset": "0x438660",
      "ram_address": "0x80058da0",
      "entry_count": 37,
      "entry_size": 12,
      "entry_format": "unknown,ram_ptr,rom_offset"
    },
    "characters": {
      "rom_offset": "0x6ecb90", 
      "ram_address": "0x800590a8",
      "entry_count": 64,
      "entry_size": 12,
      "entry_format": "unknown,ram_ptr,rom_offset"
    },
    "music": {
      "rom_offset": "0x419794",
      "ram_address": "0x802d1c14",
      "entry_count": 63,
      "entry_size": 8,
      "entry_format": "cmp_offset,decomp_size,cmp_size"
    }
  },
  "files": [
    {
      "id": 0,
      "name": "bg_sev_all_p.seg",
      "category": "background",
      "rom_offset": "0x438660",
      "compressed": true
    }
  ]
}
```

## CLI Interface

```bash
# List all files from Goldeneye ROM
pdt rom files --rom ge007.u.z64

# Extract specific file
pdt rom extract --rom ge007.u.z64 --file bg_dam_all_p.seg

# Extract all backgrounds
pdt rom extract --rom ge007.u.z64 --category backgrounds

# Show ROM info (auto-detect type)
pdt rom info --rom ge007.u.z64
```

## Practical Usage Examples

### Extracting Symbols from GE Decomp Build

```bash
# Build vanilla Goldeneye (requires decomp repo)
cd ~/src/goldeneye
make VERSION=US

# Extract symbols to JSON (separate functions/variables)
pdt ge-symbols build/u/ge007.u.elf -o ge_symbols.json

# Extract in flat format (like pd.json)
pdt ge-symbols build/u/ge007.u.elf -o ge_symbols_flat.json --format flat

# Just show summary stats
pdt ge-symbols build/u/ge007.u.elf --summary
```

### Using Symbols for Patched ROM Analysis

```bash
# Scan a patched GE ROM using vanilla symbols
pdt rom scan ~/gepdroms/ge_compilation.z64 \
    --symbols ge_symbols.json \
    -o ge_compilation_filetable.json

# This will:
# 1. Scan ROM for compressed files
# 2. Match addresses to symbol names where possible
# 3. Generate filetable with meaningful names like "bg_dam.bin" instead of "file_0123.bin"
```

### Comparing Vanilla vs Patched

```bash
# List vanilla ROM (uses built-in filetable)
pdt rom files ge007.u.z64

# List patched ROM (scans and uses symbols)
pdt rom files ge_compilation.z64 --symbols ge_symbols.json

# Extract all files from both for comparison
pdt rom extract ge007.u.z64 --all -o vanilla/
pdt rom extract ge_compilation.z64 --all -o patched/

# Compare file counts
diff -u <(ls vanilla/ | wc -l) <(ls patched/ | wc -l)
```

### Symbol-Based Address Lookup

Once you have `ge_symbols.json`, you can use it in your own tools:

```python
import json

# Load symbols
with open('ge_symbols.json') as f:
    symbols = json.load(f)

# Look up function address by name
bg_init_addr = next((addr for addr, name in symbols['functions'].items() 
                     if name == 'bgInit'), None)
print(f"bgInit is at 0x{bg_init_addr}")

# Find all functions in a specific range
stage_funcs = {addr: name for addr, name in symbols['functions'].items()
               if 0x7F000000 <= int(addr, 16) < 0x7F100000}
```

### Integration with ROM Patching Workflow

```bash
# 1. Build vanilla GE decomp
cd ~/src/goldeneye && make

# 2. Extract symbol table
pdt ge-symbols build/u/ge007.u.elf -o ge_symbols.json

# 3. Scan your patched ROM
pdt rom scan my_mod.z64 --symbols ge_symbols.json -o my_mod_filetable.json

# 4. Extract specific files by name (now possible with symbols!)
pdt rom extract my_mod.z64 --file "bgInit" --symbols ge_symbols.json

# 5. Compare extracted file to vanilla
diff vanilla/bgInit.bin modded/bgInit.bin
```

## Implementation Phases

### Phase 1: Basic Goldeneye Support (Vanilla) ✅ COMPLETED
- [x] Create `GEROMDriver` class
- [x] Implement filetable.json loading  
- [x] Add 0x1172 decompression support
- [x] Integrate into pdrom.py toolkit
- [x] Auto-detect ROM type (GE vs PD)
- [x] Test file listing from vanilla ROM with filetable

### Phase 2: Patched ROM Support (IN PROGRESS)
- [ ] Implement table scanning for patched ROMs
- [ ] Add heuristic pattern matching for compressed files
- [ ] Test with multiple patched GE ROMs
- [ ] Create filetable.json for common mods

### Phase 3: Variant Detection
- [ ] Add support for PAL and JP variants  
- [ ] Implement variant-specific table offsets
- [ ] Add ROM hash detection

### Phase 4: Enhanced Extraction
- [ ] Test file extraction with compressed files
- [ ] Add batch extraction support
- [ ] Verify decompression accuracy

### Phase 5: PD Patched ROM Support
- [ ] Test with patched PD ROMs
- [ ] Implement PD table scanning
- [ ] Add PD filetable.json support

## Testing Strategy

1. **Vanilla ROMs**: Test against known-good vanilla GE ROMs
2. **Patched ROMs**: Collect sample patched ROMs for testing
3. **Edge Cases**: Test with truncated, corrupted, or modified ROMs
4. **Comparison**: Compare extracted files against known-good extracts

## References

- `~/src/goldeneye_docs/notes/GE Documentation/rom-address-table.txt`
- `~/src/goldeneye_docs/notes/GE Documentation/note on compression.txt`
- `~/src/goldeneye_docs/notes/GE Documentation/TLB index NGEE.txt`
- `~/src/goldeneye/tools/extractor/main.c`
- `~/src/goldeneye/imagelist.u.csv`

## Future Enhancements

- GUI ROM browser
- Texture format conversion
- Model extraction
- Audio extraction with format conversion
- Improved patched ROM detection for both PD and GE
