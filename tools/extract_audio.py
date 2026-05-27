#!/usr/bin/env python3
import os
import sys
import zlib
import lzma
import argparse
import struct

def extract_audio(input_swf, out_dir):
    if not os.path.exists(input_swf):
        print(f"[-] Error: Could not find '{input_swf}'")
        sys.exit(1)

    os.makedirs(out_dir, exist_ok=True)
    base_name = os.path.basename(input_swf).replace(".swf", "")
    out_mp3 = os.path.join(out_dir, f"{base_name}_audio.mp3")

    with open(input_swf, "rb") as f:
        signature = f.read(3)
        version = f.read(1)
        file_length = struct.unpack("<I", f.read(4))[0]
        
        compressed_data = f.read()

    print(f"[*] Parsing SWF: {input_swf} ({len(compressed_data)+8:,} bytes)")

    if signature == b"FWS":
        swf_data = compressed_data
    elif signature == b"CWS":
        print("[*] Decompressing ZLIB data...")
        swf_data = zlib.decompress(compressed_data)
    elif signature == b"ZWS":
        print("[*] Decompressing LZMA data...")
        # LZMA SWF has a different header structure for the compressed part
        swf_data = lzma.decompress(compressed_data[4:]) # Skip LZMA props/dict size
    else:
        print("[-] Invalid SWF signature")
        sys.exit(1)

    # SWF Data now contains everything after the 8-byte header
    # Skip the FrameSize RECT
    pos = 0
    nbits = swf_data[pos] >> 3
    rect_bits = 5 + nbits * 4
    rect_bytes = (rect_bits + 7) // 8
    pos += rect_bytes
    
    # Skip FrameRate (2 bytes) and FrameCount (2 bytes)
    pos += 4

    print("[*] Scanning SWF tags for MP3 audio streams...")
    
    mp3_data = bytearray()
    
    def parse_tags(data_slice):
        pos = 0
        while pos < len(data_slice):
            header = struct.unpack("<H", data_slice[pos:pos+2])[0]
            pos += 2
            
            tag_type = header >> 6
            tag_length = header & 0x3F
            
            if tag_length == 0x3F:
                tag_length = struct.unpack("<I", data_slice[pos:pos+4])[0]
                pos += 4
                
            if tag_type == 0: # End tag
                break
                
            if tag_type == 39: # DefineSprite
                parse_tags(data_slice[pos+4 : pos+tag_length])
                
            if tag_type == 19 or tag_type == 14: # SoundStreamBlock or DefineSound
                block_data = data_slice[pos : pos+tag_length]
                # Find the MP3 sync word (11 bits of 1s: 0xFF followed by 0xE0 to 0xFF)
                sync_offset = -1
                for i in range(min(len(block_data)-1, 10)):
                    if block_data[i] == 0xFF and (block_data[i+1] & 0xE0) == 0xE0:
                        sync_offset = i
                        break
                        
                if sync_offset != -1:
                    mp3_data.extend(block_data[sync_offset:])
                    
            pos += tag_length

    # Start parsing after the SWF header
    parse_tags(swf_data[pos:])

    if len(mp3_data) == 0:
        print("[-] No streaming MP3 audio found in this SWF.")
        sys.exit(1)
        
    with open(out_mp3, "wb") as f:
        f.write(mp3_data)
        
    print(f"[+] Successfully extracted streaming audio!")
    print(f"  => {out_mp3} ({len(mp3_data)/1024:.1f} KB)")
    print("\n[*] ")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract streaming MP3 audio from a SWF directly")
    parser.add_argument("input_swf", help="Path to the input .swf file")
    parser.add_argument("-o", "--output", default="extracted_audio", help="Output directory for extracted audio")
    
    args = parser.parse_args()
    extract_audio(args.input_swf, args.output)
