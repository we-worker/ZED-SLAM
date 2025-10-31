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
    This sample shows how to track the position of the ZED camera 
    and displays it in a OpenGL window.
"""

import ogl_viewer.tracking_viewer as gl
import pyzed.sl as sl
import argparse
import time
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


def create_zed_compatible_calibration(calib_file_path, output_path="zed_calibration_tracking.yml"):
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
    if len(opt.input_svo_file) > 0 and opt.input_svo_file.endswith((".svo", ".svo2")):
        init.set_from_svo_file(opt.input_svo_file)
        print("[Sample] Using SVO File input: {0}".format(opt.input_svo_file))
    elif len(opt.ip_address) > 0 :
        ip_str = opt.ip_address
        if ip_str.replace(':','').replace('.','').isdigit() and len(ip_str.split('.'))==4 and len(ip_str.split(':'))==2:
            init.set_from_stream(ip_str.split(':')[0],int(ip_str.split(':')[1]))
            print("[Sample] Using Stream input, IP : ",ip_str)
        elif ip_str.replace(':','').replace('.','').isdigit() and len(ip_str.split('.'))==4:
            init.set_from_stream(ip_str)
            print("[Sample] Using Stream input, IP : ",ip_str)
        else :
            print("Unvalid IP format. Using live stream")
    if ("resolution" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.HD2K
        print("[Sample] Using Camera in resolution HD2K")
    elif ("HD1200" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.HD1200
        print("[Sample] Using Camera in resolution HD1200")
    elif ("HD1080" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.HD1080
        print("[Sample] Using Camera in resolution HD1080")
    elif ("HD720" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.HD720
        print("[Sample] Using Camera in resolution HD720")
    elif ("SVGA" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.SVGA
        print("[Sample] Using Camera in resolution SVGA")
    elif ("VGA" in opt.resolution):
        init.camera_resolution = sl.RESOLUTION.VGA
        print("[Sample] Using Camera in resolution VGA")
    elif len(opt.resolution)>0: 
        print("[Sample] No valid resolution entered. Using default")
    else : 
        print("[Sample] Using default resolution")


def main(opt):
    # 初始化相机参数
    init_params = sl.InitParameters(
        camera_resolution=sl.RESOLUTION.HD720,
        coordinate_units=sl.UNIT.METER,
        coordinate_system=sl.COORDINATE_SYSTEM.RIGHT_HANDED_Y_UP
    )
    
    # 解析命令行参数
    parse_args(init_params, opt)
    set_custom_calibration(init_params, opt)

    # 打开相机
    zed = sl.Camera()
    status = zed.open(init_params)
    if status != sl.ERROR_CODE.SUCCESS:
        print("Camera Open", status, "Exit program.")
        exit(1)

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

    if len(opt.roi_mask_file) > 0:
        mask_roi = sl.Mat()
        err = mask_roi.read(opt.roi_mask_file)
        if err <= sl.ERROR_CODE.SUCCESS:
            zed.set_region_of_interest(mask_roi, [sl.MODULE.ALL])
        else:
            print(f"Error loading Region of Interest file {opt.roi_mask_file}. Please check the path.")

    tracking_params = sl.PositionalTrackingParameters() #set parameters for Positional Tracking
    tracking_params.enable_imu_fusion = True
    tracking_params.mode = sl.POSITIONAL_TRACKING_MODE.GEN_1
    status = zed.enable_positional_tracking(tracking_params) #enable Positional Tracking
    if status != sl.ERROR_CODE.SUCCESS:
        print("[Sample] Enable Positional Tracking : "+repr(status)+". Exit program.")
        zed.close()
        exit()

    runtime = sl.RuntimeParameters()
    camera_pose = sl.Pose()

    # If there is a part of the image containing a static zone, the tracking accuracy will be significantly impacted
    # The region of interest auto detection is a feature that can be used to remove such zone by masking the irrelevant area of the image.
    # The region of interest can be loaded from a file :
    roi = sl.Mat()
    roi_name = "roi_mask.png"
    #roi.read(roi_name)
    #zed.set_region_of_interest(roi, [sl.MODULE.POSITIONAL_TRACKING])
    # or alternatively auto detected at runtime:
    roi_param = sl.RegionOfInterestParameters()

    # If the region of interest is not loaded from a file, the auto detection can be enabled
    # if opt.roi_mask_file == "":
    #     roi_param.auto_apply_module = {sl.MODULE.DEPTH, sl.MODULE.POSITIONAL_TRACKING}
    #     zed.start_region_of_interest_auto_detection(roi_param)
    #     print("[Sample]  Region Of Interest auto detection is running.")

    camera_info = zed.get_camera_information()
    # Create OpenGL viewer
    viewer = gl.GLViewer()
    viewer.init(camera_info.camera_model)
    py_translation = sl.Translation()
    pose_data = sl.Transform()

    text_translation = ""
    text_rotation = ""

    roi_state = sl.REGION_OF_INTEREST_AUTO_DETECTION_STATE.NOT_ENABLED

    while viewer.is_available():
        if zed.grab(runtime) <= sl.ERROR_CODE.SUCCESS:
            tracking_state = zed.get_position(camera_pose,sl.REFERENCE_FRAME.WORLD) #Get the position of the camera in a fixed reference frame (the World Frame)
            tracking_status = zed.get_positional_tracking_status()

            #Get rotation and translation and displays it
            if tracking_state == sl.POSITIONAL_TRACKING_STATE.OK:
                rotation = camera_pose.get_rotation_vector()
                translation = camera_pose.get_translation(py_translation)
                text_rotation = str((round(rotation[0], 2), round(rotation[1], 2), round(rotation[2], 2)))
                text_translation = str((round(translation.get()[0], 2), round(translation.get()[1], 2), round(translation.get()[2], 2)))

            pose_data = camera_pose.pose_data(sl.Transform())
            # Update rotation, translation and tracking state values in the OpenGL window
            viewer.updateData(pose_data, text_translation, text_rotation, tracking_status)

            # If the region of interest auto detection is running, the resulting mask can be saved and reloaded for later use
            if opt.roi_mask_file == "" and roi_state == sl.REGION_OF_INTEREST_AUTO_DETECTION_STATE.RUNNING and zed.get_region_of_interest_auto_detection_status() == sl.REGION_OF_INTEREST_AUTO_DETECTION_STATE.READY:
                print("Region Of Interest detection done! Saving into {}".format(roi_name))
                zed.get_region_of_interest(roi, sl.Resolution(0,0), sl.MODULE.POSITIONAL_TRACKING)
                roi.write(roi_name)

            roi_state = zed.get_region_of_interest_auto_detection_status()
        else : 
            time.sleep(0.001)
    viewer.exit()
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
        '--roi_mask_file', 
        type=str, 
        help='Path to a Region of Interest mask file', 
        default=''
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

# 使用示例:
# python positional_tracking.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ../stereo_calibration盱眙第二次.yml
