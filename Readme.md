# ZED 相机跟踪与建图 - Rerun 可视化

使用 Rerun 框架同时可视化相机画面、相机轨迹和 3D 点云。

## 安装依赖

```bash
pip install rerun-sdk pyzed numpy pyyaml
```

# ========================使用代码========================
# 轨迹与点云同时可视化
```python
python ./Main/main.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ./stereo_calibration盱眙第二次.yml 
```

# 轨迹可视化
```python
python ./Mapping/spatial_mapping.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ./stereo_calibration盱眙第二次.yml  
```

# 建图可视化
```python
python ./Pos/positional_tracking.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ./stereo_calibration盱眙第二次.yml
```