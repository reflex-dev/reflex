#!/usr/bin/env bash
# usage: cpapp.sh <src_app_dir> <dst_app_dir> : copy app source only (no .web, uploads, caches)
rm -rf "$2"; mkdir -p "$2"
tar -C "$1" --exclude=.web --exclude=uploaded_files --exclude=__pycache__ --exclude=.states --exclude=reflex.lock --exclude='*.db' --exclude=assets/external -cf - . | tar -C "$2" -xf -
