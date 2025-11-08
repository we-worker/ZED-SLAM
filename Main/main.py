#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZED相机位置跟踪与空间建图 - 使用Rerun可视化
同时显示相机画面、相机轨迹和3D点云
"""

import pyzed.sl as sl
import argparse
import numpy as np
import yaml
import rerun as rr
import json
from datetime import datetime


def opencv_matrix_constructor(loader, node):
    """自定义 YAML 构造器用于处理 OpenCV 矩阵"""
    mapping = loader.construct_mapping(node, deep=True)
    mat = np.array(mapping['data'])
    if 'rows' in mapping and 'cols' in mapping:
        mat = mat.reshape(mapping['rows'], mapping['cols'])
    return mat


yaml.add_constructor(
    'tag:yaml.org,2002:opencv-matrix', 
    opencv_matrix_constructor, 
    Loader=yaml.SafeLoader
)


def parse_yaml_calibration(calib_file_path):
    """解析 YAML 标定文件"""
    with open(calib_file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    yaml_content = []
    for line in lines:
        if line.strip().startswith('%YAML') or line.strip() == '---':
            continue
        yaml_content.append(line)
    
    return yaml.safe_load(''.join(yaml_content))


def write_opencv_matrix(f, name, matrix, rows, cols):
    """写入 OpenCV 矩阵格式到 YAML 文件"""
    f.write(f'{name}: !!opencv-matrix\n')
    f.write(f'   rows: {rows}\n')
    f.write(f'   cols: {cols}\n')
    f.write('   dt: d\n')
    f.write('   data: [ ')
    
    data = matrix.flatten().tolist()
    
    if name.startswith('D_') and len(data) < 5:
        data.extend([0.0] * (5 - len(data)))
    
    if name.startswith('D_'):
        formatted_data = [f'{v:.16e}' for v in data[:5]]
    else:
        formatted_data = [f'{v:.16e}' for v in data]
    
    f.write(', '.join(formatted_data))
    f.write(' ]\n')


def create_zed_compatible_calibration(calib_file_path, output_path="zed_calibration_combined.yml"):
    """将自定义标定文件转换为 ZED SDK 兼容的格式"""
    calib_data = parse_yaml_calibration(calib_file_path)
    
    K_LEFT = calib_data['K_LEFT']
    D_LEFT = calib_data['D_LEFT']
    K_RIGHT = calib_data['K_RIGHT']
    D_RIGHT = calib_data['D_RIGHT']
    R = calib_data['R']
    T = calib_data['T']
    image_size = calib_data.get('Size', [1920, 1200])
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('%YAML:1.0\n')
        f.write('---\n')
        f.write(f'Size: [ {image_size[0]}, {image_size[1]} ]\n')
        
        write_opencv_matrix(f, 'K_LEFT', K_LEFT, 3, 3)
        write_opencv_matrix(f, 'D_LEFT', D_LEFT, 1, 5)
        write_opencv_matrix(f, 'K_RIGHT', K_RIGHT, 3, 3)
        write_opencv_matrix(f, 'D_RIGHT', D_RIGHT, 1, 5)
        write_opencv_matrix(f, 'R', R, 3, 3)
        write_opencv_matrix(f, 'T', T, 3, 1)
    
    print(f"[Info] Created calibration file: {output_path}")
    print(f"[Info] Baseline: {abs(T[0,0]):.2f} mm")
    
    return output_path


def set_custom_calibration(init, calib_file):
    """设置自定义相机标定参数"""
    if calib_file:
        print(f"[Info] Loading custom calibration from: {calib_file}")
        try:
            zed_calib_file = create_zed_compatible_calibration(calib_file)
            init.optional_opencv_calibration_file = zed_calib_file
        except Exception as e:
            print(f"[Error] Loading calibration file: {e}")
            exit(1)


def parse_args(init, opt):
    """解析命令行参数"""
    if len(opt.input_svo_file) > 0 and opt.input_svo_file.endswith((".svo", ".svo2")):
        init.set_from_svo_file(opt.input_svo_file)
        print(f"[Info] Using SVO File: {opt.input_svo_file}")
    
    if opt.resolution == "HD2K":
        init.camera_resolution = sl.RESOLUTION.HD2K
    elif opt.resolution == "HD1200":
        init.camera_resolution = sl.RESOLUTION.HD1200
    elif opt.resolution == "HD1080":
        init.camera_resolution = sl.RESOLUTION.HD1080
    elif opt.resolution == "HD720":
        init.camera_resolution = sl.RESOLUTION.HD720
    elif opt.resolution == "VGA":
        init.camera_resolution = sl.RESOLUTION.VGA
    else:
        init.camera_resolution = sl.RESOLUTION.HD720
    
    print(f"[Info] Using resolution: {opt.resolution}")


def main(opt):
    print(f"[Info] Starting new Rerun viewer...")
    rr.init("ZED Tracking & Mapping")
    # rr.init("ZED Tracking & Mapping")
    # rr.serve_web()
    
    if opt.enable_image_logging:
        print("[Info] Image logging ENABLED (will consume more memory)")
    else:
        print("[Info] Image logging DISABLED (memory optimized for point clouds)")
    
    # 初始化相机参数
    init_params = sl.InitParameters(
        camera_resolution=sl.RESOLUTION.HD720,
        coordinate_units=sl.UNIT.METER,
        coordinate_system=sl.COORDINATE_SYSTEM.RIGHT_HANDED_Y_UP,
        depth_mode=sl.DEPTH_MODE.ULTRA,
        depth_minimum_distance=0.3,
        depth_maximum_distance=10.0
    )
    
    parse_args(init_params, opt)
    set_custom_calibration(init_params, opt.custom_calib_file)
    
    # 打开相机
    zed = sl.Camera()
    status = zed.open(init_params)
    if status != sl.ERROR_CODE.SUCCESS:
        print(f"[Error] Camera Open failed: {status}")
        exit(1)
    
    # 打印标定参数
    camera_info = zed.get_camera_information()
    calib_params = camera_info.camera_configuration.calibration_parameters
    print(f"\n[Info] Left Camera - fx: {calib_params.left_cam.fx:.2f}, "
          f"fy: {calib_params.left_cam.fy:.2f}, "
          f"cx: {calib_params.left_cam.cx:.2f}, "
          f"cy: {calib_params.left_cam.cy:.2f}")
    
    # 设置相机内参（只需设置一次）
    fx = calib_params.left_cam.fx
    fy = calib_params.left_cam.fy
    cx = calib_params.left_cam.cx
    cy = calib_params.left_cam.cy
    width = calib_params.left_cam.image_size.width
    height = calib_params.left_cam.image_size.height
    
    # 启用位置跟踪
    tracking_params = sl.PositionalTrackingParameters()
    tracking_params.enable_imu_fusion = True
    status = zed.enable_positional_tracking(tracking_params)
    if status != sl.ERROR_CODE.SUCCESS:
        print(f"[Error] Enable Positional Tracking failed: {status}")
        zed.close()
        exit(1)
    
    # 启用空间建图
    mapping_params = sl.SpatialMappingParameters()
    mapping_params.map_type = sl.SPATIAL_MAP_TYPE.FUSED_POINT_CLOUD
    mapping_params.resolution_meter = 0.05  # 5cm分辨率
    mapping_params.range_meter = 10.0
    mapping_params.use_chunk_only = True
    mapping_params.save_texture = False
    
    status = zed.enable_spatial_mapping(mapping_params)
    if status != sl.ERROR_CODE.SUCCESS:
        print(f"[Error] Enable Spatial Mapping failed: {status}")
        zed.close()
        exit(1)
    
    # 准备数据容器
    runtime = sl.RuntimeParameters()
    image = sl.Mat()
    camera_pose = sl.Pose()
    fused_pc = sl.FusedPointCloud()
    
    print("\n[Info] Starting visualization... Press Ctrl+C to stop")
    
    frame_count = 0
    camera_trajectory = []  # 用于累积相机轨迹
    
    # 统计信息
    stats = {
        'start_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'frame_pointcloud_counts': [],  # 每帧的点云数
        'camera_trajectory_points': [],  # 相机轨迹点
        'total_frames': 0,
        'total_pointcloud_count': 0,
        'average_pointcloud_per_frame': 0.0
    }
    
    try:
        while True:
            if zed.grab(runtime) == sl.ERROR_CODE.SUCCESS:
                # 获取左相机图像
                zed.retrieve_image(image, sl.VIEW.LEFT)
                img_data = image.get_data()[:, :, :3]
                img_rgb = img_data[:, :, ::-1].copy()
                
                # 记录时间（使用新的 API）
                rr.set_time("frame", sequence=frame_count)
                
                # 获取相机位姿
                tracking_state = zed.get_position(camera_pose, sl.REFERENCE_FRAME.WORLD)
                
                if tracking_state == sl.POSITIONAL_TRACKING_STATE.OK:
                    translation = camera_pose.get_translation().get()
                    rotation_matrix = camera_pose.get_rotation_matrix().r
                    
                    # ZED 坐标系调整：添加180度绕X轴旋转使相机朝向正确
                    # 原因：ZED 的 Y_UP 坐标系中，相机默认朝 +Z 方向，但可能需要翻转
                    rot_correction = np.array([
                        [1, 0, 0],
                        [0, -1, 0],
                        [0, 0, -1]
                    ], dtype=np.float32)
                    rotation_corrected = rotation_matrix @ rot_correction
                    
                    # 累积轨迹点
                    camera_trajectory.append(translation.copy())
                    
                    # 保存相机轨迹点用于统计
                    stats['camera_trajectory_points'].append(translation.tolist())
                    
                    # 记录相机轨迹(使用 LineStrips3D)
                    if len(camera_trajectory) > 1:
                        rr.log("world/camera_trajectory", 
                               rr.LineStrips3D([camera_trajectory], colors=[[0, 255, 0]]))
                    
                    # 记录相机位姿
                    rr.log("world/camera", rr.Transform3D(translation=translation, mat3x3=rotation_corrected))
                    
                    # 图像记录：使用 timeless=False 并减少记录频率以节省内存
                    # 只记录关键帧图像（每30帧记录一次）
                    if opt.enable_image_logging and frame_count % 30 == 0:
                        rr.log("world/camera/image", rr.Pinhole(
                            image_from_camera=[[fx, 0, cx], [0, fy, cy], [0, 0, 1]],
                            width=width,
                            height=height
                        ))
                        rr.log("world/camera/image", rr.Image(img_rgb))
                    
                    # 每10帧提取一次点云
                    if frame_count % 10 == 0:
                        mapping_state = zed.get_spatial_mapping_state()
                        
                        if mapping_state == sl.SPATIAL_MAPPING_STATE.OK:
                            zed.request_spatial_map_async()
                        
                        if zed.get_spatial_map_request_status_async() == sl.ERROR_CODE.SUCCESS:
                            zed.retrieve_spatial_map_async(fused_pc)
                            
                            all_vertices = []
                            all_colors = []
                            
                            # 遍历所有点云块，不仅仅是更新的块
                            for chunk in fused_pc.chunks:
                                if len(chunk.vertices) > 0:
                                    vertices = chunk.vertices[:, :3]
                                    all_vertices.append(vertices)
                                    
                                    if chunk.vertices.shape[1] == 4:
                                        color_data = chunk.vertices[:, 3].view(np.uint32)
                                        r = ((color_data >> 16) & 0xFF).astype(np.uint8)
                                        g = ((color_data >> 8) & 0xFF).astype(np.uint8)
                                        b = (color_data & 0xFF).astype(np.uint8)
                                        colors = np.column_stack([r, g, b])
                                    else:
                                        colors = np.full((len(vertices), 3), [100, 200, 200], dtype=np.uint8)
                                    
                                    all_colors.append(colors)
                            
                            if len(all_vertices) > 0:
                                vertices_all = np.vstack(all_vertices)
                                colors_all = np.vstack(all_colors)
                                
                                num_points = len(vertices_all)
                                step = max(1, num_points // 50000)
                                
                                # 保存统计信息
                                stats['frame_pointcloud_counts'].append({
                                    'frame': frame_count,
                                    'pointcloud_count': num_points
                                })
                                
                                # 点云数据:正常记录,Rerun 会优先保留点云,在内存不足时丢弃图像
                                rr.log("world/point_cloud",
                                       rr.Points3D(vertices_all[::step], colors=colors_all[::step]))
                                
                                print(f"[Info] Frame {frame_count}: Point cloud size = {num_points}")
                            else:
                                stats['frame_pointcloud_counts'].append({
                                    'frame': frame_count,
                                    'pointcloud_count': 0
                                })
                                print(f"[Info] Frame {frame_count}: No point cloud data yet")
                
                frame_count += 1
                
                if frame_count % 30 == 0:
                    print(f"[Info] Processed {frame_count} frames")
    
    except KeyboardInterrupt:
        print("\n[Info] Stopping...")
    
    finally:
        # 计算统计信息
        stats['end_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        stats['total_frames'] = frame_count
        
        # 计算总点云数(最后一帧的点云数)
        if len(stats['frame_pointcloud_counts']) > 0:
            stats['total_pointcloud_count'] = stats['frame_pointcloud_counts'][-1]['pointcloud_count']
            
            # 计算平均每帧点云数
            stats['average_pointcloud_per_frame'] = stats['total_pointcloud_count'] / stats['total_frames']
        
        # 保存统计信息到JSON文件
        stats_filename = f"stats_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(stats_filename, 'w', encoding='utf-8') as f:
            json.dump(stats, f, indent=4, ensure_ascii=False)
        print(f"\n[Info] Statistics saved to: {stats_filename}")
        
        # 打印统计摘要
        print("\n" + "="*50)
        print("运行统计摘要")
        print("="*50)
        print(f"总帧数: {stats['total_frames']}")
        print(f"总点云数: {stats['total_pointcloud_count']:,}")
        print(f"平均每帧点云数: {stats['average_pointcloud_per_frame']:,.2f}")
        print(f"相机轨迹点数: {len(stats['camera_trajectory_points'])}")
        print(f"记录点云的帧数: {len([x for x in stats['frame_pointcloud_counts'] if x['pointcloud_count'] > 0])}")
        print("="*50)
        
        # 保存点云
        if opt.save_pointcloud:
            print("\n[Info] Saving point cloud...")
            zed.extract_whole_spatial_map(fused_pc)
            fused_pc.save(opt.save_pointcloud)
            print(f"[Info] Point cloud saved to: {opt.save_pointcloud}")
        
        zed.disable_spatial_mapping()
        zed.disable_positional_tracking()
        zed.close()
        print("[Info] Done!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ZED相机位置跟踪与空间建图 - Rerun可视化"
    )
    parser.add_argument(
        '--input_svo_file', 
        type=str, 
        default='',
        help='SVO文件路径'
    )
    parser.add_argument(
        '--resolution', 
        type=str, 
        default='HD1200',
        help='分辨率: HD2K, HD1200, HD1080, HD720, VGA'
    )
    parser.add_argument(
        '--custom_calib_file', 
        type=str, 
        default='',
        help='自定义标定文件路径'
    )
    parser.add_argument(
        '--save_pointcloud',
        type=str,
        default='',
        help='保存点云的路径(例如: output.ply)'
    )

    parser.add_argument(
        '--save_rrd',
        type=str,
        default='',
        help='保存到.rrd文件而不是实时显示 (例如: recording.rrd)'
    )
    
    parser.add_argument(
        '--enable_image_logging',
        action='store_true',
        default=True,
        help='启用图像记录（会占用大量内存，默认禁用以优先保留点云）'
    )
    
    
    opt = parser.parse_args()
    main(opt)
