(function (root, factory) {
  var model = factory();

  if (typeof module === "object" && module.exports) {
    module.exports = model;
  }

  root.ArchModel = model;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var DEFAULTS = Object.freeze({
    model_tier: "standard",
    policy_in_context: true,
    case_memory: true,
    alt_source_tool: true,
    reflection_step: true,
    guardrail_mode: "code",
    approval_threshold_units: 100,
    untrusted_text_isolation: true,
    max_iterations: 6,
    tool_retries: 1,
    stuck_detection: true,
    tracing: "full",
  });

  var TARGETS = Object.freeze({
    correct: 0.9,
    iters: 6,
    cost: 0.05,
    seconds: 20,
  });

  var ACCURACY = Object.freeze({ small: 0.7, standard: 0.82, reasoning: 0.9 });
  var COST_PER_ITERATION = Object.freeze({ small: 0.002, standard: 0.006, reasoning: 0.02 });
  var SECONDS_PER_ITERATION = Object.freeze({ small: 1.2, standard: 2.0, reasoning: 5.5 });
  var TIER_ITERATION_ADJUSTMENT = Object.freeze({ small: 0.8, standard: 0, reasoning: -0.5 });

  function clamp(x, lo, hi) {
    return Math.min(Math.max(x, lo), hi);
  }

  function predict(config) {
    var cfg = Object.assign({}, DEFAULTS, config || {});
    var tier = cfg.model_tier;
    var acc = ACCURACY[tier];
    var cpi = COST_PER_ITERATION[tier];
    var lpi = SECONDS_PER_ITERATION[tier];
    var correct = acc;

    correct += cfg.policy_in_context ? 0.06 : 0;
    correct += cfg.case_memory ? 0.03 : 0;
    correct += cfg.reflection_step ? 0.02 : 0;
    correct -= cfg.alt_source_tool === false ? 0.08 : 0;

    if (cfg.max_iterations < 4) {
      correct -= 0.12;
    } else if (cfg.max_iterations < 6) {
      correct -= 0.04;
    }

    if (cfg.tool_retries === 0) {
      correct -= 0.05;
    } else if (cfg.tool_retries >= 2) {
      correct += 0.01;
    }

    correct = clamp(correct, 0, 0.98);

    var iters = 4.2;
    iters += cfg.reflection_step ? 1 : 0;
    iters -= cfg.case_memory ? 0.6 : 0;
    iters += cfg.alt_source_tool ? 0.4 : 0;
    iters += TIER_ITERATION_ADJUSTMENT[tier];
    iters += 0.06 * cfg.tool_retries;
    iters += cfg.stuck_detection === false ? 0.9 : 0;

    return {
      correct: correct,
      iters: iters,
      cost: iters * cpi,
      seconds: iters * lpi,
    };
  }

  return Object.freeze({ DEFAULTS: DEFAULTS, TARGETS: TARGETS, predict: predict });
});
