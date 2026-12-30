#!/usr/bin/env python3
"""List, inspect or register separate verified catalogue versions."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.catalogue_sources import DEFAULT_COLLECTION,load_collection,select_catalogue,register_catalogue


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection',type=Path,default=DEFAULT_COLLECTION)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('list')
    inspect=sub.add_parser('inspect');inspect.add_argument('--catalogue',required=True)
    register=sub.add_parser('register');register.add_argument('--catalogue',required=True)
    register.add_argument('--normalized',type=Path,required=True);register.add_argument('--cache',type=Path,required=True)
    register.add_argument('--verification',type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.command=='list':result=load_collection(args.collection)
        elif args.command=='inspect':result=select_catalogue(args.catalogue,args.collection)
        else:result=register_catalogue(args.catalogue,args.normalized,args.cache,args.verification,args.collection)
    except (ValueError,OSError,KeyError) as error:
        print(f'Catalogue selection failed: {error}',file=sys.stderr);return 1
    print(json.dumps(result,indent=2));return 0


if __name__=='__main__':sys.exit(main())
