#!/usr/bin/env bash
#
# Warehouse strangler audit.
#
# Lists every monolith stock MUTATION (an UPDATE of `quantity` on the product or
# product_option_value tables) that still hits the database directly, i.e. that is
# NOT routed through the Warehouse wrapper. The strangler is finished when this
# list is empty: every warehouse touchpoint goes through the one seam.
#
# Heuristic: a direct `$this->db->query("UPDATE ... `quantity` = ...")` is flagged
# unless a `$this->warehouse->` call appears within the 3 preceding lines (the
# wrapped form puts the legacy query inside the wrapper's closure).
#
# Usage: bash tools/warehouse-audit.sh   (run from anywhere)

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)/upload"

hits="$(
	find "$ROOT/catalog" "$ROOT/admin" -name '*.php' -print0 \
	| xargs -0 awk '
		FNR == 1 { wh = -10 }
		/\$this->warehouse->/ { wh = FNR }
		/\$this->db->query\("UPDATE.*"product.*`quantity` = / {
			if (FNR - wh > 3) printf "%s:%d: %s\n", FILENAME, FNR, $0
		}
	'
)"

if [ -z "$hits" ]; then
	echo "Warehouse audit: clean — every stock mutation routes through the wrapper."
else
	echo "Warehouse audit: still-direct stock writes (must reach zero):"
	echo "$hits"
	exit 1
fi
