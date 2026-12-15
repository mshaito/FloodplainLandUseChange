"""Streamlit interface for floodplain land cover change research."""
import streamlit as st
import folium
from folium.plugins import Draw, Geocoder
from streamlit_folium import st_folium
from shapely.geometry import shape, box, mapping
import geopandas as gpd
import tempfile, pathlib, io, zipfile, json
import logging, re, traceback

logger = logging.getLogger(__name__)
import numpy as np
import rasterio as rio
from rasterio.warp import calculate_default_transform, reproject, Resampling
from rasterio.transform import array_bounds
from analysis import compare, CLASSES
import sources

st.set_page_config(page_title='FPLUC | Floodplain Land Use Change',layout='wide')
st.title('Floodplain Land Use Change')
st.caption('FPLUC v1.0 • Interactive geospatial research tool')
page=st.sidebar.radio('Navigation',['Analysis','User guide','About'])
if page=='User guide':
    st.markdown('''### How to use FPLUC
1. Open Analysis. Search for a place and draw a rectangle or polygon, or upload a boundary.
2. Select a dataset and two different years. USGS and NLCD cover the contiguous United States; ESA is global within supported latitudes.
3. Choose the analysis resolution. Coarser grids reduce processing time but may miss small changes.
4. Run the analysis. Remote downloads may take several minutes or longer.
5. Inspect the maps, transition matrix and valid coverage, then download the ZIP.

On mobile, open the sidebar using the menu at the upper left. Red indicates changed land cover, green indicates unchanged land cover. Missing data are excluded from the change percentage. The floodplain is a static geomorphological estimate, not a regulatory flood zone or a prediction of flooding.''')
    st.stop()
if page=='About':
    st.markdown('''### Credits
Original notebook: Qianjin Zheng and Adnan Rajib, Hydrology and Hydroinformatics Innovation (H2I) Lab, University of Texas at Arlington (November 17, 2026).

Streamlit adaptation: Mohammad Shaito. [Research website](https://sites.google.com/view/mohammad-shaito/).

### Data and methodology
- [GFPLAIN250m](https://doi.org/10.1038/sdata.2018.309)
- [USGS historical land cover](https://doi.org/10.5066/F7KK99RR)
- [USGS land cover projections](https://doi.org/10.5066/P95AK9HP)
- [Annual NLCD](https://www.mrlc.gov/)
- [Copernicus land cover](https://cds.climate.copernicus.eu/datasets/satellite-land-cover)

Seven harmonized categories follow the original notebook. Categorical rasters are aligned using nearest-neighbor resampling on an equal-area grid (EPSG:6933). Change is a difference in category, not a measure of flood risk. Independent validation is required before operational use.''')
    st.stop()
st.subheader('1. Select a study area')
mode=st.radio('Boundary input',['Draw on map','Upload GeoJSON or zipped shapefile'],horizontal=True)
geometry=None
if mode=='Draw on map':
    m=folium.Map(location=[32.78,-96.8],zoom_start=9)
    Geocoder(add_marker=False).add_to(m)
    Draw(draw_options={'polyline':False,'circle':False,'circlemarker':False,'marker':False}).add_to(m)
    result=st_folium(m,height=450,use_container_width=True,key='aoi',returned_objects=['last_active_drawing'])
    if result.get('last_active_drawing'): geometry=shape(result['last_active_drawing']['geometry'])
else:
    upload=st.file_uploader('Boundary file',type=['geojson','zip'])
    if upload:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p=pathlib.Path(tmp)/('boundary.zip' if upload.name.endswith('.zip') else 'boundary.geojson');p.write_bytes(upload.getvalue())
                gdf=gpd.read_file('zip://'+str(p) if p.suffix=='.zip' else p)
                if gdf.crs is None: raise ValueError('Boundary must have a defined coordinate system.')
                geometry=gdf.to_crs(4326).geometry.union_all()
        except Exception as e: st.error(f'Boundary could not be read: {e}')
st.subheader('2. Configure analysis')
dataset=st.selectbox('Land cover dataset',['NLCD','USGS','ESA'])
lo,hi={'NLCD':(1985,2025),'USGS':(1941,2000),'ESA':(1992,2022)}[dataset]
a,b=st.columns(2)
first=a.number_input('Initial year',lo,hi,lo); last=b.number_input('Final year',lo,hi,hi if dataset!='NLCD' else 2024)
resolution=st.selectbox('Analysis grid (meters)',[250,300,500,1000],index=1 if dataset=='ESA' else 0)
st.caption('Year ranges follow the source notebook; availability is checked during retrieval. National downloads can be large.')
local=st.checkbox('Use local GeoTIFFs instead of remote downloads (advanced)')
if local:
    uploads=[st.file_uploader(label,type=['tif','tiff'],key=label) for label in ['Binary floodplain (1 = floodplain)','Initial raw land cover','Final raw land cover']]
if st.button('Run analysis',type='primary'):
    st.session_state.pop('output',None)
    stage = 'Validate inputs'
    try:
        if geometry is None or geometry.is_empty or not geometry.is_valid or geometry.geom_type not in ['Polygon','MultiPolygon']: raise ValueError('Select a valid polygon boundary.')
        x,y,X,Y=geometry.bounds
        if y < -86 or Y > 86 or X-x>180 or x < -180 or X > 180: raise ValueError('Boundary outside supported projection or crosses antimeridian.')
        if first>=last: raise ValueError('Final year must be later than initial year.')
        if dataset!='ESA' and not box(-125,24,-66,50).covers(geometry): raise ValueError('USGS and NLCD require a contiguous US study area.')
        with st.spinner('Retrieving and aligning data. Large downloads may take time.'):
            with tempfile.TemporaryDirectory() as tmp:
                p=pathlib.Path(tmp)
                if local:
                    if not all(uploads): raise ValueError('Upload all three rasters.')
                    paths=[p/f'input{i}.tif' for i in range(3)]
                    for path,u in zip(paths,uploads): path.write_bytes(u.getvalue())
                else:
                    stage = 'Google Earth Engine authentication'
                    sources.initialize(st.secrets)
                    stage = 'GFPLAIN250 floodplain extraction'
                    fp = sources.floodplain(geometry,p/'fp.tif')
                    stage = f'{dataset} land cover retrieval ({first})'
                    initial = sources.landcover(dataset,first,p,st.secrets,geometry)
                    stage = f'{dataset} land cover retrieval ({last})'
                    final = sources.landcover(dataset,last,p,st.secrets,geometry)
                    paths = [fp, initial, final]
                stage = 'Raster alignment and change analysis'
                out=compare(*paths,geometry,dataset,resolution)
                out['metadata']={'dataset':dataset,'initial_year':first,'final_year':last,'resolution_m':resolution,'source':'uploaded rasters' if local else 'remote','boundary':mapping(geometry)}
                st.session_state.output=out
    except Exception as e:
        # Record the failing stage and stack frames without dumping credentials,
        # request URLs, local variables, or raw exception messages into logs.
        logger.error("Analysis failed at %s (%s)\n%s", stage, type(e).__name__,
                     "".join(traceback.format_list(traceback.extract_tb(e.__traceback__))))
        # Earth Engine errors often contain useful diagnostic text. Redact URLs
        # and suppress messages mentioning sensitive credential material.
        detail = re.sub(r'https?://[^\s<>]+', '[URL removed]', str(e))
        if re.search(r'private.key|token|credential|secret|authorization|password|api.key|bearer', detail, re.I):
            detail = '[Sensitive diagnostic omitted]'
        logger.error("Diagnostic: %s", detail[:1500])
        st.error(f'Analysis failed at: {stage} ({type(e).__name__}).')
        st.info('Open Manage app to view the diagnostic logs. Do not share credentials.')
        if stage == 'Validate inputs' and isinstance(e, ValueError):
            st.caption(detail)
if 'output' in st.session_state:
    out=st.session_state.output; meta=out['metadata']; st.subheader('3. Results')
    st.caption(f"{meta['dataset']} | {meta['initial_year']} to {meta['final_year']} | {meta['resolution_m']} m grid")
    cols=st.columns(4)
    for col,label,key in zip(cols,['Floodplain km²','Comparable km²','Changed km²','Changed % of comparable'],['flood_km2','valid_km2','changed_km2','percent']):
        v=out[key];col.metric(label,'N/A' if v is None else f'{v:,.2f}')
    if out['valid_km2']<out['flood_km2']: st.warning('Some floodplain cells lack comparable land cover data.')
    st.dataframe(out['matrix']);st.caption('Transition matrix (km²): rows = initial category, columns = final category.')
    st.bar_chart(out['matrix'].sum(axis=1).rename('Initial').to_frame().join(out['matrix'].sum(axis=0).rename('Final')))
    colors=np.array([[0,0,0,0],[40,110,220,210],[220,50,50,220],[180,150,100,220],[25,110,55,220],[140,190,80,220],[240,190,50,220],[100,180,180,220]],dtype=np.uint8)
    profile=out['profile']; bounds=array_bounds(profile['height'],profile['width'],profile['transform'])
    tr,w,h=calculate_default_transform(profile['crs'],'EPSG:4326',profile['width'],profile['height'],*bounds)
    west,south,east,north=array_bounds(h,w,tr)
    m=folium.Map();m.fit_bounds([[south,west],[north,east]])
    for name,arr in out['arrays'].items():
        dest=np.zeros((h,w),dtype='uint8');reproject(arr,dest,src_transform=profile['transform'],src_crs=profile['crs'],dst_transform=tr,dst_crs='EPSG:4326',resampling=Resampling.nearest)
        palette=colors.copy()
        if name=='change':palette[1]=[30,150,70,190]
        folium.raster_layers.ImageOverlay(palette[dest],[[south,west],[north,east]],name=name,show=name=='change').add_to(m)
    folium.GeoJson(meta['boundary'],name='Boundary',style_function=lambda _: {'fillOpacity':0,'color':'black'}).add_to(m);folium.LayerControl().add_to(m)
    st_folium(m,height=500,use_container_width=True,key='results_map',returned_objects=[])
    st.caption('Change layer: green = unchanged, red = changed. Land cover layers: blue water, red developed, tan barren, dark green forest, light green grass/shrub, yellow agriculture, teal wetlands.')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name,arr in out['arrays'].items():
            with rio.MemoryFile() as mem:
                with mem.open(**profile) as dst: dst.write(arr,1)
                z.writestr(name+'.tif',mem.read())
        z.writestr('transitions_km2.csv',out['matrix'].to_csv());z.writestr('map.html',m.get_root().render());z.writestr('metadata.json',json.dumps({**meta,**{k:out[k] for k in ['flood_km2','valid_km2','changed_km2','percent']}},indent=2))
    st.download_button('Download results ZIP',buf.getvalue(),'FPLUC_results.zip','application/zip')
