"use strict";

const fs = require("fs");
const path = require("path");
const { predict } = require("./model.js");

const configPath = path.resolve(__dirname, "..", "agent_config.json");
const config = JSON.parse(fs.readFileSync(configPath, "utf8"));

for (const argument of process.argv.slice(2)) {
  const separator = argument.indexOf("=");
  if (separator < 1) {
    throw new Error(`Expected a key=value argument, received: ${argument}`);
  }

  const key = argument.slice(0, separator);
  const value = argument.slice(separator + 1);
  config[key] = value === "true" ? true : value === "false" ? false : value;
}

process.stdout.write(`${JSON.stringify(predict(config))}\n`);
