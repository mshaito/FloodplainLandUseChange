"""Align categorical rasters on an equal-area grid and measure change."""
import numpy as np
import rasterio as rio
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from shapely.geometry import mapping
from shapely.ops import transform
from pyproj import Transformer
import pandas as pd

CLASSES = ['Water','Developed','Barren','Forest','Grass/shrub','Agriculture','Wetlands']
LOOKUP = {'USGS': {1:1,2:2,3:2,4:2,5:2,6:2,7:3,8:4,9:4,10:4,11:5,12:5,13:6,14:5,15:7,16:7,17:1}, 'NLCD': {11:1,12:1,21:2,22:2,23:2,24:2,31:3,41:4,42:4,43:4,51:5,52:5,71:5,81:6,82:6,90:7,95:7}, 'ESA': {**dict.fromkeys([10,11,12,20,30,40],6),**dict.fromkeys([50,60,61,62,70,71,72,80,81,82,90,100,160,170],4),**dict.fromkeys([110,120,121,122,130,140,150,151,152,153],5),180:7,190:2,200:3,201:3,202:3,210:1,220:1}}

def compare(fp, first, last, geometry, dataset, resolution):
    # Equal-area projection makes every output cell represent the same area.
    crs='EPSG:6933'
    geom=transform(Transformer.from_crs(4326,6933,always_xy=True).transform,geometry)
    x,y,X,Y=geom.bounds
    w,h=int(np.ceil((X-x)/resolution)),int(np.ceil((Y-y)/resolution))
    if w*h>4_000_000 or min(w,h)<1: raise ValueError('Choose a smaller region or coarser grid.')
    affine=from_origin(x,Y,resolution,resolution)
    def read(path):
        # Nearest-neighbor resampling preserves categorical class codes.
        with rio.open(path) as src:
            dst=np.full((h,w),-9999,dtype='int32')
            reproject(rio.band(src,1),dst,src_transform=src.transform,src_crs=src.crs,src_nodata=src.nodata,dst_transform=affine,dst_crs=crs,dst_nodata=-9999,resampling=Resampling.nearest)
        return dst
    flood=(read(fp)==1)&geometry_mask([mapping(geom)],(h,w),affine,invert=True)
    def classify(raw):
        out=np.zeros(raw.shape,dtype='uint8')
        for old,new in LOOKUP[dataset].items(): out[raw==old]=new
        return out
    a,b=classify(read(first)),classify(read(last))
    valid=flood&(a>0)&(b>0)
    changed=valid&(a!=b)
    cell=resolution**2/1e6
    matrix=np.zeros((7,7))
    np.add.at(matrix,(a[valid]-1,b[valid]-1),cell)
    change=np.where(valid,np.where(changed,2,1),0).astype('uint8')
    profile=dict(driver='GTiff',height=h,width=w,count=1,dtype='uint8',crs=crs,transform=affine,nodata=0,compress='deflate')
    return dict(flood_km2=float(flood.sum()*cell),valid_km2=float(valid.sum()*cell),changed_km2=float(changed.sum()*cell),percent=float(100*changed.sum()/valid.sum()) if valid.any() else None,matrix=pd.DataFrame(matrix,index=CLASSES,columns=CLASSES),arrays={'floodplain':flood.astype('uint8'),'initial':np.where(valid,a,0).astype('uint8'),'final':np.where(valid,b,0).astype('uint8'),'change':change},profile=profile)
