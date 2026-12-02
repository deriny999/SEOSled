"""Verify the runtime Shift_JIS mapping against the pinned WHATWG index.

Read a separately acquired copy of https://encoding.spec.whatwg.org/index-jis0208.txt.
No network, no runtime dependency on the external index, no raw site data.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from url_resolution import _shift_jis_encoder, decode_legacy_html

SHA256 = "341dcde7e8b984e9c7bbf5ed75c8da7c6087d47083a1a2b3ed558bfd5bef9468"

def pair(pointer):
    lead,trail=divmod(pointer,188)
    return bytes((lead+(0x81 if lead<31 else 0xc1),trail+(0x40 if trail<63 else 0x41)))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    body=args.index.read_bytes()
    if len(body)>512*1024 or hashlib.sha256(body).hexdigest()!=SHA256:
        raise ValueError("unexpected official index bytes")
    index={}
    for line in body.decode("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            fields=line.split()
            pointer,code=int(fields[0]),int(fields[1],16)
            if pointer in index:raise ValueError("duplicate pointer")
            index[pointer]=code
    if len(index)!=7724:raise ValueError("unexpected index size")
    expected={}
    for pointer,code in sorted(index.items()):
        if not 8272<=pointer<=8835:
            expected.setdefault(code,pair(pointer))
    decoder_differences=[pointer for pointer,code in index.items()
                         if decode_legacy_html(pair(pointer),"shift_jis")!=chr(code)]
    private_differences=[pointer for pointer in range(8836,10716)
                         if decode_legacy_html(pair(pointer),"shift_jis")!=chr(0xe000+pointer-8836)]
    actual=_shift_jis_encoder()
    differences=sum(actual.get(k)!=v for k,v in expected.items())
    extras=len(set(actual)-set(expected))
    if len(expected)!=7326 or differences or extras or decoder_differences or private_differences:
        raise ValueError("runtime mapping differs from pinned index")
    result={"scope":"Pinned WHATWG index verification, offline",
            "index_sha256":SHA256,"python":sys.version.split()[0],
            "decoder_index_pairs":len(index),"decoder_private_pairs":1880,
            "encoder_codepoints":len(expected),"differences":0}
    with args.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)

if __name__=="__main__":main()
