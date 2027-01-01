// Lay out one ELK JSON graph: `node elk_runner.js <elk.bundled.js>`, stdin to stdout.
"use strict";

const ELK = require(process.argv[2]);

let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => (input += chunk));
process.stdin.on("end", () => {
  new ELK()
    .layout(JSON.parse(input))
    .then((graph) => process.stdout.write(JSON.stringify(graph)))
    .catch((error) => {
      process.stderr.write(String((error && error.message) || error));
      process.exitCode = 1;
    });
});
