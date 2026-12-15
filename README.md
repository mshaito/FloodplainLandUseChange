# FPLUC v1.0
Floodplain Land Use Change, a new Streamlit adaptation of the November 17, 2026 notebook by Qianjin Zheng and Adnan Rajib (H2I Lab, UTA). Adaptation prepared for Mohammad Shaito.

## Run locally
Use Python 3.11 or 3.12. Create a virtual environment, run `pip install -r requirements.txt`, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, fill in your credentials, then run `streamlit run app.py`.

## Deploy
Upload the project to GitHub, excluding secrets. In Streamlit Community Cloud choose `app.py` and paste the real TOML into Advanced settings > Secrets. Register your Earth Engine Cloud project and grant the service account appropriate Earth Engine access. Accept the Copernicus dataset terms with the account associated with your token. Never commit private keys. Rotate the token exposed in the original notebook.

## Files
- `app.py`: user interface, boundary selection, maps, statistics and ZIP exports.
- `sources.py`: Earth Engine floodplain retrieval and USGS/NLCD/ESA download adapters.
- `analysis.py`: raster alignment, harmonization, change detection and equal-area statistics.
- `requirements.txt`: dependencies.

## User workflow
Draw a polygon or upload a GeoJSON/zipped shapefile, select a dataset, two years and resolution, run analysis and download results. Advanced mode accepts three local GeoTIFFs (binary floodplain and two raw categorical land cover rasters), bypassing remote credentials. All input rasters must have valid georeferencing. Use the sidebar for guidance and credits.

## Method and limitations
The seven-class mapping is inherited from the original notebook. Unlike its subtraction method, this implementation compares categories directly after nearest-neighbor alignment in EPSG:6933. Area is estimated by counting equal-area cells; boundary discretization and resolution affect estimates. The change denominator is the floodplain area with valid observations in both years. Unmapped classes are excluded. Static floodplain boundaries are not flood hazard predictions. Dataset ranges are inherited from the notebook, not verified live. NLCD 2025 uses only categorical land cover, if available. USGS lookup and CDS versions depend on external services. Large national downloads may exceed Community Cloud resources; use small AOIs and local clipped rasters if necessary. No live remote service validation has been performed. Do not use for regulatory decisions without validation.

## References and setup
- https://doi.org/10.1038/sdata.2018.309
- https://doi.org/10.5066/F7KK99RR
- https://doi.org/10.5066/P95AK9HP
- https://www.mrlc.gov/
- https://cds.climate.copernicus.eu/datasets/satellite-land-cover
- https://developers.google.com/earth-engine/guides/service_account
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management
