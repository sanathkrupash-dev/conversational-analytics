{#-
  Publish the Apache Ossie document that dbt writes on every parse/build
  (target/osi_document.json) as a Snowflake semantic view. Snowflake only; step 3.

    dbt build --target snowflake
    python ../scripts/prepare_ossie_for_snowflake.py      # metric formulas on declared fields (see that script)
    dbt run-operation publish_semantic_view --target snowflake --args '{view_name: sv_sales_ossie}'

  `make sf-publish` runs both steps.

  dbt always names the exported model "semantic_model", so the name is rewritten to
  view_name before calling Snowflake's loader. Adapted from Snowflake's quickstart
  "Getting started with dbt and semantic views using Apache Ossie".
-#}
{% macro publish_semantic_view(view_name='sv_sales_ossie', doc_path='target/osi_document_snowflake.json') %}
{% if execute %}
  {% if target.type != 'snowflake' %}
    {{ exceptions.raise_compiler_error("publish_semantic_view only runs on Snowflake (use --target snowflake).") }}
  {% endif %}
  {%- set schema = target.database ~ '.' ~ generate_schema_name('semantic', none) -%}
  {%- set stage = schema ~ '.ossie_publish' -%}
  {%- set doc_file = doc_path.split('/')[-1] -%}
  {% do run_query("create schema if not exists " ~ schema) %}
  {% do run_query("create temporary stage if not exists " ~ stage ~ " file_format = (type = json)") %}
  {% do run_query("put 'file://" ~ doc_path ~ "' @" ~ stage ~ " auto_compress = false overwrite = true") %}
  {% set publish %}
    execute immediate $$
    declare
      doc varchar;
    begin
      select to_json(object_insert($1, 'semantic_model',
               array_construct(object_insert($1:semantic_model[0], 'name', '{{ view_name }}', true)), true))
        into :doc
        from @{{ stage }}/{{ doc_file }};
      call system$create_semantic_view_from_ossie_yaml('{{ schema }}', :doc);
      return 'published {{ schema }}.{{ view_name }}';
    end;
    $$
  {% endset %}
  {% set result = run_query(publish) %}
  {{ log(result.columns[0].values()[0], info=true) }}
{% endif %}
{% endmacro %}
