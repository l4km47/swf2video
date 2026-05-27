#!/usr/bin/env python3
import os
import sys
import argparse

def extract_swfs(input_exe, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    
    print(f"[*] Scanning {input_exe} for SWF signatures...")
    try:
        data = open(input_exe, "rb").read()
    except FileNotFoundError:
        print(f"[-] Error: Could not find '{input_exe}'")
        sys.exit(1)
        
    signatures = {b"FWS": "uncompressed", b"CWS": "zlib", b"ZWS": "lzma"}
    found = []
    
    for i in range(len(data) - 3):
        chunk = data[i:i+3]
        if chunk in signatures:
            # Read SWF length from bytes 4-7 (little-endian uint32)
            swf_len = int.from_bytes(data[i+4:i+8], "little")
            found.append((i, chunk.decode(), signatures[chunk], swf_len))
            print(f"  offset={i:>10}  type={chunk.decode()}  ({signatures[chunk]})  reported_size={swf_len:,} bytes")
            
    if not found:
        print("[-] No SWF signatures found.")
        sys.exit(1)
        
    print(f"\n[*] Found {len(found)} SWF(s). Extracting...")
    
    extracted = []
    for offset, sig, compression, swf_len in found:
        # Clamp length to file bounds in case the SWF size header is malformed
        end = min(offset + swf_len, len(data))
        swf_data = data[offset:end]
        
        base_name = os.path.basename(input_exe).replace(".exe", "")
        out_swf = os.path.join(out_dir, f"{base_name}_{offset}.swf")
        
        with open(out_swf, "wb") as f:
            f.write(swf_data)
            
        extracted.append(out_swf)
        print(f"[+] Saved {out_swf} ({len(swf_data):,} bytes)")
        
    print(f"\n[*] Extraction complete! Extracted {len(extracted)} file(s).")
    print(f"[*] You can now upload these .swf files to the SWF2Video Dashboard.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract embedded .swf files from Flash Projector .exe files")
    parser.add_argument("input_exe", help="Path to the .exe file")
    parser.add_argument("-o", "--output", default="extracted_swfs", help="Output directory for extracted SWFs")
    
    args = parser.parse_args()
    extract_swfs(args.input_exe, args.output)
