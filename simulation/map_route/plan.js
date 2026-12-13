// Offline CLI: node plan.js scenario.json [options.json] > route.json
'use strict';
const { readFileSync } = require('node:fs');
const { grid, plan } = require('./planner.js');
const read = (path) => JSON.parse(readFileSync(path, 'utf8'));
try {
  const { map, ...scenario } = read(process.argv[2]);
  const options = process.argv[3] ? read(process.argv[3]) : {};
  console.log(JSON.stringify(plan(grid(map), { ...scenario, ...options })));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
