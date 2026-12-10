# Per-player EPA on pass plays

The run uses the resolved game turn table (FULL). The panel has 46,954 pass player-plays over 34,392 plays and 115 defensive backs. 0 player-plays have no EPA and are left out of every fit; nothing is imputed. 109 players have at least 20 player-plays and 92 have at least 75.

**Question 1.** The player fixed-effects 30-60 estimate is 0.119 EPA (95% CI 0.042 to 0.197). Beside it, the pooled 30-60 difference is 0.121 EPA with a play-clustered SE of 0.041. The player estimate is a player-and-play weighted within-player difference, not an equal-player average. Tau-squared for this contrast is 0.0491 with I-squared 0.3% over 106 players.

The honest per-player check is the contrast split-half. For 30-60 it is r = 0.041 (Spearman-Brown 0.060) over 85 players with at least two rows in both cells in both halves. That number says how much of a per-player band difference is reproducible rather than noise, and it is weak at this n.

**Question 2.** Raw EPA has an SD of 1.653. The SD of player means is 0.207, while the median within-player SD is 1.639. The one-way play partition puts 100.0% of the variance at the play level. After the player fixed-effects 7-band model, the play share is 97.1%. Most of the variation is within a player's own plays, not between players, and a large part of it belongs to the play.

**Question 3, what is not estimable.** Per-player band coefficients and random slopes by band are not estimated. The 30-45 band has 472 player-plays over 85 players, median 4.0 per player, maximum 19, and 17 players with at least 10. The 45-60 band has 1,372 player-plays, median 8.0, maximum 44. Combined 30-60 has 1,844 player-plays, median 11.0, maximum 59. A per-player slope would rest on single-digit plays against an EPA SD near 1.65. 0 players have no turn at all (0 rows); with player fixed effects they enter the intercept and no band coefficient.

A player's no-turn baseline is not a clean counterfactual. None means the detector found no turn of at least 30 degrees on that play, not that the player ran straight. That limitation is the same as in the pooled table.

**What the table cannot say.** A turn exists because a route broke, so turning is endogenous to the play. EPA is a play-level outcome: every defensive back on the play carries the same value, so the estimate is a property of the play type and route, not of the player's turning skill. The play cluster and the play variance component carry that dependence. Everything here is an association.
