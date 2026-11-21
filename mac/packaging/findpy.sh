# Sets PY to a Python 3.9-3.13 interpreter (PySide6 6.8 supports these). Source this file.
find_python() {
  PY=""
  local c
  for c in python3.12 python3.11 python3.13 python3.10 python3.9 \
           /Library/Frameworks/Python.framework/Versions/{3.12,3.11,3.13,3.10,3.9}/bin/python3 \
           /opt/homebrew/bin/python3.{12,11,13,10,9} /usr/local/bin/python3.{12,11,13,10,9} python3; do
    if command -v "$c" >/dev/null 2>&1 && \
       "$c" -c 'import sys; sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,13) else 1)' 2>/dev/null; then
      PY="$(command -v "$c")"
      return 0
    fi
  done
  return 1
}
