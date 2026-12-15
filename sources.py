"""Remote data access. Credentials are supplied by the deployment administrator."""
import json, io, zipfile, pathlib
import requests
import ee
import rasterio
from shapely.geometry import mapping

def initialize(settings):
    info=dict(settings['earth_engine'])
    project=info.pop('project_id')
    credentials=ee.ServiceAccountCredentials(info['client_email'],key_data=json.dumps({**info,'project_id':project}))
    ee.Initialize(credentials,project=project)

def export(image, geometry, scale, path):
    url=image.getDownloadURL({'region':mapping(geometry),'scale':scale,'crs':'EPSG:6933','format':'GEO_TIFF'})
    response=requests.get(url,timeout=180); response.raise_for_status()
    pathlib.Path(path).write_bytes(response.content)
    with rasterio.open(path): pass
    return path

def floodplain(geometry,path):
    region=ee.Geometry(mapping(geometry))
    image=ee.ImageCollection('projects/sat-io/open-datasets/GFPLAIN250').filterBounds(region).mosaic().remap([0],[1]).unmask(0).clip(region).rename('floodplain')
    return export(image,geometry,250,path)

def download(url,path):
    with requests.get(url,stream=True,timeout=(30,300)) as r:
        r.raise_for_status()
        with open(path,'wb') as f:
            for chunk in r.iter_content(1024*1024): f.write(chunk)
    return path

def landcover(dataset,year,folder,settings,geometry):
    folder=pathlib.Path(folder); target=folder/f'{year}.tif'
    if dataset=='NLCD':
        # Use categorical annual land cover only, never fractional imperviousness.
        name=f'Annual_NLCD_LndCov_{year}_CU_C1V2'
        archive=download(f'https://www.mrlc.gov/downloads/sciweb1/shared/mrlc/data-bundles/{name}.zip',folder/f'{year}.zip')
        with zipfile.ZipFile(archive) as z:
            matches=[n for n in z.namelist() if pathlib.Path(n).name==name+'.tif']
            if len(matches)!=1: raise ValueError('Expected categorical NLCD raster not found.')
            import shutil
            with z.open(matches[0]) as src,open(target,'wb') as dst: shutil.copyfileobj(src,dst)
    elif dataset=='USGS':
        import gdown,pandas as pd
        archive=folder/'lookup.zip'
        gdown.download(id='1C_0bSvaPMj_7u3qhNitBQUb-F0mOPxRs',output=str(archive),quiet=True)
        with zipfile.ZipFile(archive) as z:
            table=pd.read_csv(z.open(next(n for n in z.namelist() if n.endswith('.csv'))))
        links=table.loc[table.Year.astype(str)==str(year),'Link']
        if len(links)!=1: raise ValueError('Year not available in USGS lookup.')
        download(links.iloc[0],target)
    else:
        import cdsapi,xarray as xr,rioxarray
        client=cdsapi.Client(url='https://cds.climate.copernicus.eu/api',key=settings['copernicus']['key'])
        archive=folder/f'{year}.zip'
        client.retrieve('satellite-land-cover',{'variable':'all','year':[str(year)],'version':['v2_0_7cds' if year<2016 else 'v2_1_1']},str(archive))
        import shutil
        with zipfile.ZipFile(archive) as z:
            name=next(n for n in z.namelist() if n.endswith('.nc'))
            nc=folder/f'{year}.nc'
            with z.open(name) as src,open(nc,'wb') as dst: shutil.copyfileobj(src,dst)
        with xr.open_dataset(nc) as ds:
            x,y,X,Y=geometry.bounds
            da=ds['lccs_class'].squeeze(drop=True)
            lat=slice(Y,y) if da.lat[0]>da.lat[-1] else slice(y,Y)
            da.sel(lat=lat,lon=slice(x,X)).rio.set_spatial_dims(x_dim='lon',y_dim='lat').rio.write_crs(4326).rio.to_raster(target)
    return target
