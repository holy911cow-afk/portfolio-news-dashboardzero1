# Portfolio News Dashboard - fixed version

Replace your old `app.py` with this fixed version.

## Fixes

- Fixes the raw HTML showing in the Sector News table by rendering the table with Streamlit components.
- Adds a bigger trusted-domain list, so smaller non-US holdings have a better chance of returning results.
- For company news, tries Marketaux symbols first, then falls back to keyword search.
- Adds optional API debug info in the sidebar.

## Streamlit secrets

In Streamlit Community Cloud, add your key as:

```toml
MARKETAUX_API_KEY = "your_key_here"
```

Do not put your key in GitHub code.
