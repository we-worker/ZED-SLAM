########################################################################
#
# Copyright (c) 2022, STEREOLABS.
#
# All rights reserved.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
# A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
# OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
# THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
########################################################################

"""
    This sample shows how to capture a real-time 3D reconstruction      
    of the scene using the Spatial Mapping API. The resulting mesh      
    is displayed as a wireframe on top of the left image using OpenGL.  
    Spatial Mapping can be started and stopped with the Space Bar key
"""
import sys
import time
import pyzed.sl as sl
import ogl_viewer.viewer as gl
import argparse
import yaml
import numpy as np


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
    
    # 跳过 OpenCV YAML 头部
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
    
    # 确保畸变系数有5个元素
    if name.startswith('D_') and len(data) < 5:
        data.extend([0.0] * (5 - len(data)))
    
    # 格式化数据
    if name.startswith('D_'):
        formatted_data = [f'{v:.16e}' for v in data[:5]]
    else:
        formatted_data = [f'{v:.16e}' for v in data]
    
    f.write(', '.join(formatted_data))
    f.write(' ]\n')


def create_zed_compatible_calibration(calib_file_path, output_path="zed_calibration.yml"):
    """将自定义标定文件转换为 ZED SDK 兼容的格式"""
    calib_data = parse_yaml_calibration(calib_file_path)
    
    # 提取参数
    K_LEFT = calib_data['K_LEFT']
    D_LEFT = calib_data['D_LEFT']
    K_RIGHT = calib_data['K_RIGHT']
    D_RIGHT = calib_data['D_RIGHT']
    R = calib_data['R']
    T = calib_data['T']
    image_size = calib_data.get('Size', [1920, 1200])
    
    # 写入 ZED SDK 兼容格式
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
    
    # 打印标定信息
    print(f"[Sample] Created ZED-compatible calibration file: {output_path}")
    print(f"[Sample] Image size: {image_size}")
    print(f"[Sample] Left camera fx={K_LEFT[0,0]:.2f}, fy={K_LEFT[1,1]:.2f}, "
          f"cx={K_LEFT[0,2]:.2f}, cy={K_LEFT[1,2]:.2f}")
    print(f"[Sample] Right camera fx={K_RIGHT[0,0]:.2f}, fy={K_RIGHT[1,1]:.2f}, "
          f"cx={K_RIGHT[0,2]:.2f}, cy={K_RIGHT[1,2]:.2f}")
    print(f"[Sample] Baseline: {abs(T[0,0]):.2f} mm")
    
    return output_path


def set_custom_calibration(init, opt):
    """设置自定义相机标定参数"""
    if opt.custom_calib_file:
        print(f"[Sample] Loading custom calibration from: {opt.custom_calib_file}")
        try:
            zed_calib_file = create_zed_compatible_calibration(opt.custom_calib_file)
            init.optional_opencv_calibration_file = zed_calib_file
        except Exception as e:
            print(f"[Sample] Error loading calibration file: {e}")
            exit(1)


def parse_args(init, opt):
    """解析命令行参数并设置InitParameters"""
    if len(opt.input_svo_file) > 0:
        init.set_from_svo_file(opt.input_svo_file)
        print(f"[Sample] Using SVO file: {opt.input_svo_file}")
    
    if len(opt.ip_address) > 0:
        init.set_from_stream(opt.ip_address)
        print(f"[Sample] Using stream from: {opt.ip_address}")
    
    if len(opt.resolution) > 0:
        resolution_dict = {
            'HD2K': sl.RESOLUTION.HD2K,
            'HD1200': sl.RESOLUTION.HD1200,
            'HD1080': sl.RESOLUTION.HD1080,
            'HD720': sl.RESOLUTION.HD720,
            'SVGA': sl.RESOLUTION.SVGA,
            'VGA': sl.RESOLUTION.VGA
        }
        if opt.resolution in resolution_dict:
            init.camera_resolution = resolution_dict[opt.resolution]
            print(f"[Sample] Using resolution: {opt.resolution}")
        else:
            print(f"[Sample] Invalid resolution: {opt.resolution}")


def main(opt):
    # 初始化相机参数
    init = sl.InitParameters()
    init.depth_mode = sl.DEPTH_MODE.NEURAL
    init.coordinate_units = sl.UNIT.METER
    init.coordinate_system = sl.COORDINATE_SYSTEM.RIGHT_HANDED_Y_UP
    init.depth_maximum_distance = 8.
    
    # 解析命令行参数
    parse_args(init, opt)
    set_custom_calibration(init, opt)
    
    # 打开相机
    zed = sl.Camera()
    status = zed.open(init)
    if status != sl.ERROR_CODE.SUCCESS:
        print("Camera Open : "+repr(status)+". Exit program.")
        exit()
    
    # 打印实际使用的标定参数
    camera_info = zed.get_camera_information()
    calib_params = camera_info.camera_configuration.calibration_parameters
    
    print("\n[Sample] Camera calibration parameters:")
    print(f"Left Camera - fx: {calib_params.left_cam.fx:.2f}, "
          f"fy: {calib_params.left_cam.fy:.2f}, "
          f"cx: {calib_params.left_cam.cx:.2f}, "
          f"cy: {calib_params.left_cam.cy:.2f}")
    print(f"Right Camera - fx: {calib_params.right_cam.fx:.2f}, "
          f"fy: {calib_params.right_cam.fy:.2f}, "
          f"cx: {calib_params.right_cam.cx:.2f}, "
          f"cy: {calib_params.right_cam.cy:.2f}")
    
    camera_infos = zed.get_camera_information()
    pose = sl.Pose()
    
    tracking_state = sl.POSITIONAL_TRACKING_STATE.OFF
    positional_tracking_parameters = sl.PositionalTrackingParameters()
    positional_tracking_parameters.set_floor_as_origin = True
    returned_state = zed.enable_positional_tracking(positional_tracking_parameters)
    if returned_state != sl.ERROR_CODE.SUCCESS:
        print("Enable Positional Tracking : "+repr(returned_state)+". Exit program.")
        exit()
    
    if opt.build_mesh:
        spatial_mapping_parameters = sl.SpatialMappingParameters(
            resolution=sl.MAPPING_RESOLUTION.MEDIUM,
            mapping_range=sl.MAPPING_RANGE.MEDIUM,
            max_memory_usage=2048,
            save_texture=False,
            use_chunk_only=True,
            reverse_vertex_order=False,
            map_type=sl.SPATIAL_MAP_TYPE.MESH
        )
        pymesh = sl.Mesh() 
    else:
        spatial_mapping_parameters = sl.SpatialMappingParameters(
            resolution=sl.MAPPING_RESOLUTION.MEDIUM,
            mapping_range=sl.MAPPING_RANGE.MEDIUM,
            max_memory_usage=2048,
            save_texture=False,
            use_chunk_only=True,
            reverse_vertex_order=False,
            map_type=sl.SPATIAL_MAP_TYPE.FUSED_POINT_CLOUD
        )
        pymesh = sl.FusedPointCloud()

    tracking_state = sl.POSITIONAL_TRACKING_STATE.OFF
    mapping_state = sl.SPATIAL_MAPPING_STATE.NOT_ENABLED
    
    runtime_parameters = sl.RuntimeParameters()
    runtime_parameters.confidence_threshold = 50
    
    mapping_activated = False

    image = sl.Mat()  
    point_cloud = sl.Mat()
    pose = sl.Pose()

    viewer = gl.GLViewer()

    viewer.init(zed.get_camera_information().camera_configuration.calibration_parameters.left_cam, 
                pymesh, int(opt.build_mesh))
    print("Press on 'Space' to enable / disable spatial mapping")
    print("Disable the spatial mapping after enabling it will output a .obj mesh file")
    last_call = time.time()
    
    while viewer.is_available():
        if zed.grab(runtime_parameters) <= sl.ERROR_CODE.SUCCESS:
            zed.retrieve_image(image, sl.VIEW.LEFT)
            tracking_state = zed.get_position(pose)

            if mapping_activated:
                mapping_state = zed.get_spatial_mapping_state()
                duration = time.time() - last_call
                if duration > .5 and viewer.chunks_updated():
                    zed.request_spatial_map_async()
                    last_call = time.time()

                if zed.get_spatial_map_request_status_async() == sl.ERROR_CODE.SUCCESS:
                    zed.retrieve_spatial_map_async(pymesh)
                    viewer.update_chunks()

            change_state = viewer.update_view(image, pose.pose_data(), tracking_state, mapping_state)

            if change_state:
                if not mapping_activated:
                    init_pose = sl.Transform()
                    zed.reset_positional_tracking(init_pose)

                    spatial_mapping_parameters.resolution_meter = sl.SpatialMappingParameters().get_resolution_preset(sl.MAPPING_RESOLUTION.MEDIUM)
                    spatial_mapping_parameters.use_chunk_only = True
                    spatial_mapping_parameters.save_texture = False
                    
                    if opt.build_mesh:
                        spatial_mapping_parameters.map_type = sl.SPATIAL_MAP_TYPE.MESH
                    else:
                        spatial_mapping_parameters.map_type = sl.SPATIAL_MAP_TYPE.FUSED_POINT_CLOUD

                    zed.enable_spatial_mapping(spatial_mapping_parameters)
                    pymesh.clear()
                    viewer.clear_current_mesh()
                    last_call = time.time()
                    mapping_activated = True
                else:
                    zed.extract_whole_spatial_map(pymesh)

                    if opt.build_mesh:
                        filter_params = sl.MeshFilterParameters()
                        filter_params.set(sl.MESH_FILTER.MEDIUM) 
                        pymesh.filter(filter_params, True)
                        viewer.clear_current_mesh()

                        if spatial_mapping_parameters.save_texture:
                            print("Save texture set to : {}".format(spatial_mapping_parameters.save_texture))
                            pymesh.apply_texture(sl.MESH_TEXTURE_FORMAT.RGBA)

                    filepath = "mesh_gen.obj"
                    status = pymesh.save(filepath)
                    if status:
                        print("Mesh saved under " + filepath)
                    else:
                        print("Failed to save the mesh under " + filepath)
                    
                    mapping_state = sl.SPATIAL_MAPPING_STATE.NOT_ENABLED
                    mapping_activated = False
    
    image.free(memory_type=sl.MEM.CPU)
    pymesh.clear()
    zed.disable_spatial_mapping()
    zed.disable_positional_tracking()
    zed.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--input_svo_file', 
        type=str, 
        help='Path to an .svo file, if you want to replay it',
        default=''
    )
    parser.add_argument(
        '--ip_address', 
        type=str, 
        help='IP Adress, in format a.b.c.d:port or a.b.c.d, if you have a streaming setup', 
        default=''
    )
    parser.add_argument(
        '--resolution', 
        type=str, 
        help='Resolution, can be either HD2K, HD1200, HD1080, HD720, SVGA or VGA', 
        default=''
    )
    parser.add_argument(
        '--build_mesh', 
        help='Either the script should plot a mesh or point clouds of surroundings', 
        action='store_true'
    )
    parser.add_argument(
        '--custom_calib_file', 
        type=str, 
        help='Path to custom calibration file', 
        default=''
    )
    
    opt = parser.parse_args()
    
    if len(opt.input_svo_file) > 0 and len(opt.ip_address) > 0:
        print("Specify only input_svo_file or ip_address, or none to use wired camera, not both. Exit program")
        exit()
    
    main(opt)

# python spatial_mapping.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ../stereo_calibration盱眙第二次.yml