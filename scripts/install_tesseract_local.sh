#!/bin/sh
# Instala Tesseract en tools/ sin permisos de administrador.
# Si ya tienes tesseract en el PATH, no hace falta ejecutar esto.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
DEST="$ROOT/tools/tesseract"
if [ -x "$DEST/tesseract.sh" ]; then
  echo "Tesseract local ya está en $DEST"
  exit 0
fi
mkdir -p "$DEST"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cd "$TMP"
apt-get download tesseract-ocr tesseract-ocr-eng tesseract-ocr-spa tesseract-ocr-osd libtesseract5 liblept5
for deb in ./*.deb; do
  dpkg-deb -x "$deb" "$DEST"
done
cat > "$DEST/tesseract.sh" << 'EOF'
#!/bin/sh
DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
export LD_LIBRARY_PATH="$DIR/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TESSDATA_PREFIX="$DIR/usr/share/tesseract-ocr/5/tessdata"
exec "$DIR/usr/bin/tesseract" "$@"
EOF
chmod +x "$DEST/tesseract.sh"
echo "Listo: $DEST/tesseract.sh"
