#!/bin/bash
set -euo pipefail

# Pinned versions used when the tools are not installed locally.
SASS_VERSION=1.109.0
UGLIFY_VERSION=3.19.3

if command -v sass >/dev/null 2>&1; then
  SASS=(sass)
else
  echo "sass not found, using npx sass@${SASS_VERSION}" >&2
  SASS=(npx --yes "sass@${SASS_VERSION}")
fi

if command -v uglifyjs >/dev/null 2>&1; then
  UGLIFY=(uglifyjs)
else
  echo "uglifyjs not found, using npx uglify-js@${UGLIFY_VERSION}" >&2
  UGLIFY=(npx --yes "uglify-js@${UGLIFY_VERSION}")
fi

CURDIR=$(dirname "$(readlink -f "$0")")
CSSDIR=$CURDIR/zerobin/static/css/
JSDIR=$CURDIR/zerobin/static/js/

MAIN_JS_OUTPUT=${JSDIR}main.min.js
CSS_OUTPUT=${CSSDIR}style.min.css

: > "$CSS_OUTPUT"

echo "Compressing CSS..."

echo $'\n''/* Prettify */' >> "$CSS_OUTPUT"
"${SASS[@]}" --no-source-map --style=compressed "${CSSDIR}prettify.css" >> "$CSS_OUTPUT"

echo $'\n''/* Desert prettify theme */' >> "$CSS_OUTPUT"
"${SASS[@]}" --no-source-map --style=compressed "${CSSDIR}desert.css" >> "$CSS_OUTPUT"

echo $'\n''/* Bootswatch bootstrap theme */' >> "$CSS_OUTPUT"
"${SASS[@]}" --no-source-map --style=compressed "${CSSDIR}bootswatch.4.5.css" >> "$CSS_OUTPUT"

echo $'\n''/* Our own CSS */' >> "$CSS_OUTPUT"
"${SASS[@]}" --no-source-map --style=compressed "${CSSDIR}style.css" >> "$CSS_OUTPUT"

echo "Compressing JS..."

: > "$MAIN_JS_OUTPUT"

echo $'\n''/* Vue */' >> "$MAIN_JS_OUTPUT"
"${UGLIFY[@]}" "${JSDIR}vue.js" >> "$MAIN_JS_OUTPUT"

# strip the "use strict" statement because it will apply to all the files
# TODO: file a bug report to SJCL to invite them to use the function syntax
echo $'\n''/* SJCL */' >> "$MAIN_JS_OUTPUT"
"${UGLIFY[@]}" "${JSDIR}sjcl.js" | sed 's/"use strict";//' >> "$MAIN_JS_OUTPUT"

echo $'\n''/* Our own JS */' >> "$MAIN_JS_OUTPUT"
"${UGLIFY[@]}" "${JSDIR}behavior.js" >> "$MAIN_JS_OUTPUT"

echo $'\n''/* Prettify */' >> "$MAIN_JS_OUTPUT"
"${UGLIFY[@]}" "${JSDIR}prettify.min.js" >> "$MAIN_JS_OUTPUT"

echo "Done"
