select
    trim(product)          as product_name,
    trim(series)           as product_series,
    sales_price            as list_price_usd
from {{ ref('products') }}
