-- Evaluate and research now share one output schema (AnalysisResult): overview +
-- bull_case + bear_case + detailed_analysis, replacing the old signal/reasoning/source
-- fields, so both flows render the same card template on the frontend.

alter table evaluations
  add column if not exists overview text,
  add column if not exists bull_case text,
  add column if not exists bear_case text,
  add column if not exists detailed_analysis text;

alter table evaluations
  drop column if exists signal,
  drop column if exists reasoning,
  drop column if exists source;
