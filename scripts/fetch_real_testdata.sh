#!/usr/bin/env bash
# Verifies testdata/real/ (committed small images and git-ignored big/) by sha256.
# A missing file is restored only if REAL_TESTDATA_SRC is set to a directory that
# holds the originals, laid out as REAL_TESTDATA_SRC/<relative path>. Originals are only read.
set -euo pipefail
dest="$(cd "$(dirname "$0")/.." && pwd)/testdata/real"
mkdir -p "$dest/big"
fail=0
SRC="${REAL_TESTDATA_SRC:-}"

fetch() { # name sha256 original
    local out="$dest/$1"
    if [ ! -f "$out" ] || ! echo "$2  $out" | sha256sum -c --status; then
        if [ ! -f "$3" ]; then
            echo "MISSING original: $3" >&2; fail=1; return
        fi
        cp -- "$3" "$out"
    fi
    if echo "$2  $out" | sha256sum -c --status; then
        echo "ok $1"
    else
        echo "SHA256 MISMATCH: $1 (from $3)" >&2; fail=1
    fi
}

fetch icon_favicon16.png b2bb59fd0b6caec7c6d2a7a18dec6e2f23d61824df8ff3aedf48aeeb23c27748 \
    "$SRC/cjy-review/main-run/repos/solid-primitives/site/public/favicons/favicon-16x16.png"
fetch icon_idle16_palette.png 78fb3fb0ec11f61bc6cf0947f3c3923aa18e1c6513684058ed0fa01ac858143e \
    "$SRC/podman/storage/overlay/0c278d3b1352e16909b510e98673cf1dc5f88460ef05a1dcd12b51983ebb1e42/diff/usr/local/lib/python3.13/idlelib/Icons/idle_16.png"
fetch icon_storelogo50.png 91a54024dd47230991546088f2e75d3e3199b3ccc9fe40f3f6b7d3bf1cbf7776 \
    "$SRC/cjy-review/main-run/repos/solid-primitives/packages/storage/tauri-storage/src-tauri/icons/StoreLogo.png"
fetch logo_eof_softalpha.png 14fed8dd790f83ccf68d466039e6276d48d846b9373073b8a1c54502ec15cd81 \
    "$SRC/mxml-timing-tools/editor-on-fire/bin/tutorial/logo.png"
fetch logo_solid_wide.png 1610d0d8eae7c7fbc2b92a84b192c0c7be57ac0c722db9f53802ba6095c4b667 \
    "$SRC/cjy-review/main-run/repos/solid-primitives/assets/img/logo.png"
fetch icon_pwa512.png ad0b0fee2aa8735aa8fd5fd1519d2ee3f5143b1d0f4ccba78a383cbdef34dcce \
    "$SRC/open-guitar-tabs/apps/player-pwa/public/pwa-512x512.png"
fetch ui_file_drop_zone.png d9332bc1a7ebcfa2d8e1aa067e066fcdc14fa70a804e58bf3e0d8c23555a27a8 \
    "$SRC/ogt-xa3.1-shots/file-drop-zone-idle-light.png"
fetch ui_tab_picker.png 206997edd9ec95d19e2d361f7238bf97992b20d1c277f44f88e2e68d447a8cc4 \
    "$SRC/tab-picker-land.png"
fetch ui_player_screenshot.png 1abd9a77f5118465d1932eeebca2e5bdab246b29711ccd5c6932807af49826a2 \
    "$SRC/glycerine-player.png"
fetch grey_chord_labels.png 5dd552cfd98299c1d053d7b861702d700a2957e588ac1b49c771b82b299572c2 \
    "$SRC/chord-keyframes-2/label_crops/tab_033000.png"
fetch grey_chart_ocr.png bcbec8e757401e6462f89e77e067937399c18288d44c3925acbd4f49c5a56d94 \
    "$SRC/video-tab-otJ2EdCsRNA/review/008500_chart_ocr.png"
fetch diagram_sequence_dark.png 26d6d1c7baaccc85f02ee0063716e9cc29e95499df5adf39b87e6f9fe5a17cd0 \
    "$SRC/arch-render/architecture-sequence.png"
fetch big/poster_mushroom_guide.png 67e8470d96ca6aa1df3dcc3eaa96efe8666d00460881ae9a1299b4d5580f3ac0 \
    "$SRC/posters-cogumelos/previews/sintra-1.png"
fetch big/oversize_c4_components.png 306049bee293a8d883dd4a284719450963f31ca6b048475666c141184c01712c \
    "$SRC/arch-render/c4/creator-l3-components.png"

exit "$fail"
