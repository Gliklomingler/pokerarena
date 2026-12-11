Parameter files for the modular bot (keys: see bots/modular.hpp). Load with `arena --param-bot NAME=FILE`.
- base_eq.cfg / base_hpi.cfg: the two starting points (eq core, hpi core).
- The tuner keeps its versions in tuning/<cohort>/: champion.cfg (current best), gen_XXX.cfg (history), log.csv.
  v1 = total-bankroll cohort (tuning/tb), v2 = instant-run-off cohort (tuning/iro).
