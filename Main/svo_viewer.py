########################################################################
#
# SVO Viewer with playback controls
# 支持播放、暂停、倍速、时间轴拖动等功能
#
########################################################################

import sys
import cv2
import pyzed.sl as sl
import argparse
import numpy as np


class SVOViewer:
    def __init__(self, svo_path, custom_calib_file=None):
        self.svo_path = svo_path
        self.custom_calib_file = custom_calib_file
        
        # 初始化相机参数
        self.init = sl.InitParameters()
        self.init.set_from_svo_file(svo_path)
        self.init.svo_real_time_mode = False  # 关闭实时模式，允许快进/慢放
        self.init.coordinate_units = sl.UNIT.METER
        
        # 如果有自定义标定文件
        if custom_calib_file:
            print(f"[Viewer] Loading custom calibration from: {custom_calib_file}")
            try:
                self.init.optional_opencv_calibration_file = custom_calib_file
            except Exception as e:
                print(f"[Viewer] Error loading calibration file: {e}")
        
        # 打开相机
        self.zed = sl.Camera()
        status = self.zed.open(self.init)
        if status != sl.ERROR_CODE.SUCCESS:
            print(f"Camera Open : {repr(status)}. Exit program.")
            exit(1)
        
        # 获取视频信息
        self.nb_frames = self.zed.get_svo_number_of_frames()
        self.fps = self.zed.get_camera_information().camera_configuration.fps
        
        print(f"[Viewer] SVO contains {self.nb_frames} frames")
        print(f"[Viewer] Camera FPS: {self.fps}")
        
        # 播放控制参数
        self.is_playing = True
        self.current_frame = 0
        self.playback_speed = 1.0  # 播放速度倍数
        
        # 创建图像容器
        self.image = sl.Mat()
        self.runtime = sl.RuntimeParameters()
        
        # 窗口名称
        self.window_name = "ZED SVO Viewer - Left Camera"
        
    def on_trackbar(self, val):
        """时间轴拖动回调"""
        self.current_frame = val
        self.zed.set_svo_position(val)
        
    def on_speed_trackbar(self, val):
        """速度控制回调"""
        if val == 0:
            self.playback_speed = 0.1
        elif val <= 10:
            self.playback_speed = val / 10.0
        elif val <= 30:
            # 1x - 10x
            self.playback_speed = (val - 10) / 2.0 + 1.0
        else:
            # 10x - 100x
            self.playback_speed = (val - 30) * 90.0 / 70.0 + 10.0
    
    def create_control_panel(self, frame):
        """创建控制面板"""
        h, w = frame.shape[:2]
        panel_height = 100
        panel = np.zeros((panel_height, w, 3), dtype=np.uint8)
        
        # 显示信息
        info_text = f"Frame: {self.current_frame}/{self.nb_frames-1} | Speed: {self.playback_speed:.1f}x | "
        info_text += "Playing" if self.is_playing else "Paused"
        
        cv2.putText(panel, info_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 
                    0.6, (255, 255, 255), 1, cv2.LINE_AA)
        
        # 显示控制说明
        controls = "Space: Pause/Play | Left/Right: -/+10 frames | +/-: Speed | R: Reset | Q: Quit"
        cv2.putText(panel, controls, (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 
                    0.5, (200, 200, 200), 1, cv2.LINE_AA)
        
        # 将控制面板添加到图像下方
        combined = np.vstack([frame, panel])
        return combined
    
    def run(self):
        """运行查看器"""
        # 创建窗口
        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(self.window_name, 1280, 720)
        
        # 创建时间轴滑块
        cv2.createTrackbar("Frame", self.window_name, 0, self.nb_frames - 1, self.on_trackbar)
        
        # 创建速度控制滑块 (0-100: 0.1x-100x)
        cv2.createTrackbar("Speed x10", self.window_name, 10, 100, self.on_speed_trackbar)
        
        print("\n[Viewer] Controls:")
        print("  Space     - Pause/Play")
        print("  Left/Right - Step backward/forward 10 frames")
        print("  , / .     - Step backward/forward 1 frame")
        print("  + / -     - Increase/Decrease speed")
        print("  R         - Reset to beginning")
        print("  Q / ESC   - Quit")
        print(f"\n[Viewer] Speed range: 0.1x - 100x")
        
        last_display_frame = None
        
        while True:
            if self.is_playing:
                # 高速播放时跳帧
                if self.playback_speed > 2.0:
                    # 计算要跳过的帧数
                    frame_skip = int(self.playback_speed / 2.0)
                    new_pos = min(self.nb_frames - 1, self.current_frame + frame_skip)
                    self.zed.set_svo_position(new_pos)
                    self.current_frame = new_pos
                
                # 抓取帧
                err = self.zed.grab(self.runtime)
                
                if err == sl.ERROR_CODE.SUCCESS:
                    # 获取左目图像
                    self.zed.retrieve_image(self.image, sl.VIEW.LEFT)
                    
                    # 转换为OpenCV格式
                    frame = self.image.get_data()
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_RGBA2RGB)
                    
                    # 更新当前帧号
                    self.current_frame = self.zed.get_svo_position()
                    cv2.setTrackbarPos("Frame", self.window_name, self.current_frame)
                    
                    # 添加控制面板
                    display_frame = self.create_control_panel(frame_rgb)
                    last_display_frame = display_frame
                    
                    # 显示图像
                    cv2.imshow(self.window_name, display_frame)
                    
                elif err == sl.ERROR_CODE.END_OF_SVOFILE_REACHED:
                    print("\n[Viewer] End of SVO file reached")
                    self.is_playing = False
                    self.current_frame = 0
                    self.zed.set_svo_position(0)
                    cv2.setTrackbarPos("Frame", self.window_name, 0)
                
            else:
                # 暂停时，只在需要时重新读取帧
                if last_display_frame is None:
                    self.zed.retrieve_image(self.image, sl.VIEW.LEFT)
                    frame = self.image.get_data()
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_RGBA2RGB)
                    display_frame = self.create_control_panel(frame_rgb)
                    last_display_frame = display_frame
                    cv2.imshow(self.window_name, display_frame)
                else:
                    cv2.imshow(self.window_name, last_display_frame)
            
            # 根据播放速度计算等待时间
            if self.playback_speed > 2.0:
                # 高速播放时使用最小等待时间
                wait_time = 1
            else:
                wait_time = max(1, int(1000 / (self.fps * self.playback_speed)))
            
            key = cv2.waitKey(wait_time) & 0xFF
            
            # 键盘控制
            if key == ord('q') or key == 27:  # Q or ESC
                break
            elif key == ord(' '):  # Space - 播放/暂停
                self.is_playing = not self.is_playing
                print(f"[Viewer] {'Playing' if self.is_playing else 'Paused'}")
            elif key == ord('r') or key == ord('R'):  # R - 重置
                self.current_frame = 0
                self.zed.set_svo_position(0)
                cv2.setTrackbarPos("Frame", self.window_name, 0)
                print("[Viewer] Reset to beginning")
            elif key == 81 or key == 2:  # Left arrow - 后退10帧
                new_pos = max(0, self.current_frame - 10)
                self.zed.set_svo_position(new_pos)
                self.current_frame = new_pos
                cv2.setTrackbarPos("Frame", self.window_name, new_pos)
                last_display_frame = None  # 强制重新读取帧
            elif key == 83 or key == 3:  # Right arrow - 前进10帧
                new_pos = min(self.nb_frames - 1, self.current_frame + 10)
                self.zed.set_svo_position(new_pos)
                self.current_frame = new_pos
                cv2.setTrackbarPos("Frame", self.window_name, new_pos)
                last_display_frame = None  # 强制重新读取帧
            elif key == ord(','):  # , - 后退1帧
                new_pos = max(0, self.current_frame - 1)
                self.zed.set_svo_position(new_pos)
                self.current_frame = new_pos
                cv2.setTrackbarPos("Frame", self.window_name, new_pos)
                last_display_frame = None  # 强制重新读取帧
            elif key == ord('.'):  # . - 前进1帧
                new_pos = min(self.nb_frames - 1, self.current_frame + 1)
                self.zed.set_svo_position(new_pos)
                self.current_frame = new_pos
                cv2.setTrackbarPos("Frame", self.window_name, new_pos)
                last_display_frame = None  # 强制重新读取帧
            elif key == ord('+') or key == ord('='):  # + - 加速
                if self.playback_speed < 1.0:
                    self.playback_speed = min(1.0, self.playback_speed + 0.1)
                elif self.playback_speed < 10.0:
                    self.playback_speed = min(10.0, self.playback_speed + 0.5)
                else:
                    self.playback_speed = min(100.0, self.playback_speed + 5.0)
                
                # 更新滑块
                if self.playback_speed <= 1.0:
                    speed_val = int(self.playback_speed * 10)
                elif self.playback_speed <= 10.0:
                    speed_val = int((self.playback_speed - 1.0) * 2 + 10)
                else:
                    speed_val = int((self.playback_speed - 10.0) * 70.0 / 90.0 + 30)
                cv2.setTrackbarPos("Speed x10", self.window_name, speed_val)
                print(f"[Viewer] Speed: {self.playback_speed:.1f}x")
                
            elif key == ord('-') or key == ord('_'):  # - - 减速
                if self.playback_speed <= 1.0:
                    self.playback_speed = max(0.1, self.playback_speed - 0.1)
                elif self.playback_speed <= 10.0:
                    self.playback_speed = max(1.0, self.playback_speed - 0.5)
                else:
                    self.playback_speed = max(10.0, self.playback_speed - 5.0)
                
                # 更新滑块
                if self.playback_speed <= 1.0:
                    speed_val = int(self.playback_speed * 10)
                elif self.playback_speed <= 10.0:
                    speed_val = int((self.playback_speed - 1.0) * 2 + 10)
                else:
                    speed_val = int((self.playback_speed - 10.0) * 70.0 / 90.0 + 30)
                cv2.setTrackbarPos("Speed x10", self.window_name, speed_val)
                print(f"[Viewer] Speed: {self.playback_speed:.1f}x")
        
        # 清理
        self.close()
    
    def close(self):
        """关闭资源"""
        self.image.free()
        self.zed.close()
        cv2.destroyAllWindows()
        print("\n[Viewer] Closed")


def main():
    parser = argparse.ArgumentParser(description="ZED SVO Viewer with playback controls")
    parser.add_argument(
        '--input_svo_file',
        type=str,
        required=True,
        help='Path to the .svo file'
    )
    parser.add_argument(
        '--custom_calib_file',
        type=str,
        default='',
        help='Path to custom calibration file (optional)'
    )
    
    args = parser.parse_args()
    
    if not args.input_svo_file:
        print("Error: Please specify an SVO file with --input_svo_file")
        exit(1)
    
    # 创建并运行查看器
    calib_file = args.custom_calib_file if args.custom_calib_file else None
    viewer = SVOViewer(args.input_svo_file, calib_file)
    viewer.run()


if __name__ == "__main__":
    main()

# 使用示例:
# python svo_viewer.py --input_svo_file ../2/ZEDX_SN41045583.svo2
# python svo_viewer.py --input_svo_file ../2/ZEDX_SN41045583.svo2 --custom_calib_file ../stereo_calibration盱眙第二次.yml
