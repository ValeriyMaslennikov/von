# scripts/archive/ — одноразовые диагностики прошлых этапов

Здесь лежат диагностические скрипты, которые писались под конкретную отладку
этапа (STAGE-*.md отчёты) и не входят в стандартный цикл проверки
(instructions.md §53: pytest, ruff, evo_headless, e2e_gateway_check,
golden_slice, transfer_integrity).

Ссылки на них в отчётах `reports/STAGE-*.md` остаются исторически верными —
сценарии воспроизведения прошлого расследования сохранены здесь в исходном
виде. Запускать их стоит только при повторении соответствующей проблемы.

| Скрипт | Этап / расследование |
|---|---|
| fleet_diag.py, fleet_diag2.py, die_trace.py, rover_trace.py, window_trace.py | STAGE-ASTRO6 (смертность флота, роверы, окна) |
| rover_loop_trace.py, diag_deaths.py, diag_energy.py | отладка цикла ровера / смертей / энергетики |
| evo_trace.py, evo_diag.py, evo_freeze_diag.py | эволюция: трассировка, диагностика, заморозка (STAGE-LAUNCH-PHYS10) |
| warp_mine_trace.py, warp_evo_check.py | варп-добыча / варп-эволюция (STAGE-ASTRO4) |
| diag_mining.py | STAGE-ASTRO4 (добыча) |
| rate_probe.py, bench_tally.py | STAGE-UI-TIME-3D-PHYS11 (шкала времени, талия бенчей) |
| proto_mapgen.py | ранняя карта поверхности |
| ws_goto_check.py, ws_lineage_check.py | WS goto / родословная (STAGE-SURF3D-SUMMARY-PHYS8, architecture_audit) |
| dedup_repair.py | дедупликация ремонтов |
| interstellar_probe_check.py | ранний межзвёздный чек (CHANGELOG) |
