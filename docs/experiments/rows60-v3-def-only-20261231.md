# ROWS60 V3 Def-Only Selection

Date: 2026-12-31
Status: NOT RUN. Prepared because exact old ROW60_IDS were not found in repo.

ROWS60_V2 was rejected for NAME60 use because it contained 8 root_cause
non-def target rows, giving def_target 52/60, diag27 overlap 9, and
diag27 union 78. Old NAME60 plus diag27 union was recorded as 80.

## Selection

- Algorithm: deterministic round-robin over def-target validation rows sorted by category and id.
- Rows: 60
- Def target rows: 60/60
- Categories: {'bug_repair': 10, 'edge_cases': 10, 'refactoring': 10, 'regression': 10, 'repository': 10, 'specification': 10}
- Diag27 overlap: 9
- Diag27 union: 78
- Comparable to old NAME60: no

Row IDs:

["crv1_bug_repair_0007", "crv1_edge_cases_0011", "crv1_refactoring_0005", "crv1_regression_0006", "crv1_repository_0001", "crv1_specification_0003", "crv1_bug_repair_0008", "crv1_edge_cases_0023", "crv1_refactoring_0006", "crv1_regression_0025", "crv1_repository_0021", "crv1_specification_0005", "crv1_bug_repair_0012", "crv1_edge_cases_0026", "crv1_refactoring_0012", "crv1_regression_0031", "crv1_repository_0025", "crv1_specification_0017", "crv1_bug_repair_0044", "crv1_edge_cases_0037", "crv1_refactoring_0016", "crv1_regression_0036", "crv1_repository_0037", "crv1_specification_0029", "crv1_bug_repair_0045", "crv1_edge_cases_0040", "crv1_refactoring_0020", "crv1_regression_0048", "crv1_repository_0049", "crv1_specification_0032", "crv1_bug_repair_0050", "crv1_edge_cases_0041", "crv1_refactoring_0033", "crv1_regression_0058", "crv1_repository_0052", "crv1_specification_0036", "crv1_bug_repair_0051", "crv1_edge_cases_0043", "crv1_refactoring_0034", "crv1_regression_0059", "crv1_repository_0056", "crv1_specification_0040", "crv1_bug_repair_0052", "crv1_edge_cases_0044", "crv1_refactoring_0039", "crv1_regression_0060", "crv1_repository_0058", "crv1_specification_0044", "crv1_bug_repair_0074", "crv1_edge_cases_0048", "crv1_refactoring_0046", "crv1_regression_0076", "crv1_repository_0063", "crv1_specification_0066", "crv1_bug_repair_0081", "crv1_edge_cases_0054", "crv1_refactoring_0055", "crv1_regression_0080", "crv1_repository_0066", "crv1_specification_0069"]

## Gates

Old NAME60 thresholds name_ok at least 47/60 and args_ok at least 42/60
apply only if exact old ROW60_IDS are recovered and measured.

For ROWS60_V3_DEF_ONLY, record BASE_CR4 baseline first. Candidate must
not regress versus that V3 baseline on name_ok or args_ok, name_extended
must stay near 0, foundation must stay 6/6, teacher validation120 must
be recorded, candidate SHA-256 must be read back, and diag27 or V3
executed_pass must improve above its own BASE result before promotion.
