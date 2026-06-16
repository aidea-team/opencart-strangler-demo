-- The wrapper's routing knob: percentage of warehouse READS served by the BC.
-- Owned by the Warehouse wrapper, read once per request from oc_setting.
-- Default 0 (everything from the monolith). Changeable live via SQL/Adminer or
-- the Block 4 GUI. Idempotent: re-running re-establishes the default.

DELETE FROM `oc_setting` WHERE `key` = 'warehouse_read_pct';

INSERT INTO `oc_setting` (`store_id`, `code`, `key`, `value`, `serialized`)
VALUES (0, 'warehouse', 'warehouse_read_pct', '0', 0);
