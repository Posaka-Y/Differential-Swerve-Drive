// Offline CLI: node plan.js scenario.json [options.json] [--compare] > route.json
'use strict';
const { readFileSync } = require('node:fs');
const { grid, plan, speedStages, speedSummary } = require('./planner.js');
const read = (path) => JSON.parse(readFileSync(path, 'utf8'));
try {
  const args = process.argv.slice(2);
  const compare = args.at(-1) === '--compare';
  if (compare) args.pop();
  const { map, ...scenario } = read(args[0]);
  const options = args[1] ? read(args[1]) : {};
  const result = plan(grid(map), { ...scenario, ...options });
  if (compare) result.speed_comparison = speedSummary(speedStages(result));
  console.log(JSON.stringify(result));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
