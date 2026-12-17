# Case 0001: Duplicate column name in CSV parsing

## Error summary
- **Error message**: "duplicate column name: price"
- **Tool attempted**: `csv.read` (pantano-harness plugin)
- **Failure count**: 2x (same method, same arguments)
- **Status**: open - requires method change per Lesson 5

## Context
The CSV parser in the RAM price tracker is rejecting duplicate column headers. The "price" column name exists twice in the target sheet, violating pandas/pandas-like library requirements that each column name must be unique.

## Rule applied (0005-two-failures-then-change-method.md)
Same failure mode twice → stop. Change method: different tool, different entry point, or ask tutor.

## Action taken so far
Attempted `pantano-harness` CSV parse with identical parameters twice. Both failures logged without modification.

## Proposed resolution
1. Read the actual data file to inspect column structure directly
2. Rename/merge duplicate columns before parsing
3. Use terminal (Python) for data inspection if needed

---
*Created: 0001-duplicate-column.md*  
*Tutor reference: tutor-channel / lessons/0005-two-failures-then-change-method.md*
