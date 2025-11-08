"""
SVO2 文件信息快速查看工具
快速显示帧数、IMU数据量等基本信息
支持多线程完整扫描
"""

import sys
import argparse
import pyzed.sl as sl
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading


def process_frame_range(svo_path, start_frame, end_frame, thread_id):
    """处理指定范围的帧（线程工作函数）"""
    # 每个线程独立打开相机
    init_params = sl.InitParameters()
    init_params.set_from_svo_file(svo_path)
    init_params.svo_real_time_mode = False
    init_params.depth_mode = sl.DEPTH_MODE.NONE
    
    zed = sl.Camera()
    err = zed.open(init_params)
    if err != sl.ERROR_CODE.SUCCESS:
        print(f"[Thread {thread_id}] Error opening SVO: {repr(err)}")
        return 0, set()
    
    runtime = sl.RuntimeParameters()
    imu_count = 0
    saved_timestamps = set()
    
    # 跳转到起始帧
    zed.set_svo_position(start_frame)
    
    # 清空初始缓存
    zed.grab(runtime)
    temp_sensor = sl.SensorsData()
    while zed.get_sensors_data(temp_sensor, sl.TIME_REFERENCE.CURRENT) == sl.ERROR_CODE.SUCCESS:
        pass
    
    previous_timestamp_ns = None
    
    for frame_idx in range(start_frame, end_frame):
        err = zed.grab(runtime)
        
        if err == sl.ERROR_CODE.SUCCESS:
            # 获取当前帧时间戳
            image_timestamp = zed.get_timestamp(sl.TIME_REFERENCE.IMAGE)
            current_timestamp_ns = image_timestamp.get_nanoseconds()
            
            # 获取该帧的IMU数据
            imu_time_lower = previous_timestamp_ns if previous_timestamp_ns is not None else 0
            
            while True:
                sensor_data = sl.SensorsData()
                status = zed.get_sensors_data(sensor_data, sl.TIME_REFERENCE.CURRENT)
                
                if status != sl.ERROR_CODE.SUCCESS:
                    break
                
                imu_data = sensor_data.get_imu_data()
                if imu_data.is_available:
                    imu_ts = imu_data.timestamp.get_nanoseconds()
                    
                    # 避免重复统计
                    if imu_ts in saved_timestamps:
                        break
                    
                    # 检查是否超出当前帧范围
                    if imu_ts > current_timestamp_ns + 10_000_000:  # 10ms容差
                        break
                    
                    if imu_ts >= imu_time_lower:
                        imu_count += 1
                        saved_timestamps.add(imu_ts)
                else:
                    break
            
            previous_timestamp_ns = current_timestamp_ns
        elif err == sl.ERROR_CODE.END_OF_SVOFILE_REACHED:
            break
    
    zed.close()
    return imu_count, saved_timestamps


def get_svo_info_full_scan(svo_path, num_threads=4):
    """完整扫描模式 - 多线程处理所有帧"""
    
    # 初始化参数
    init_params = sl.InitParameters()
    init_params.set_from_svo_file(svo_path)
    init_params.svo_real_time_mode = False
    init_params.depth_mode = sl.DEPTH_MODE.NONE
    
    # 打开相机获取基本信息
    zed = sl.Camera()
    err = zed.open(init_params)
    if err != sl.ERROR_CODE.SUCCESS:
        print(f"错误: 无法打开SVO文件 - {repr(err)}")
        return None
    
    # 获取基本信息
    nb_frames = zed.get_svo_number_of_frames()
    camera_info = zed.get_camera_information()
    fps = camera_info.camera_configuration.fps
    

    
    zed.close()
    
    # 多线程完整扫描
    print(f"\n正在进行完整扫描（使用 {num_threads} 个线程）...")
    print(f"这将精确统计所有 {nb_frames} 帧的IMU数据...")
    
    # 计算每个线程处理的帧范围
    frames_per_thread = nb_frames // num_threads
    frame_ranges = []
    
    for i in range(num_threads):
        start = i * frames_per_thread
        end = (i + 1) * frames_per_thread if i < num_threads - 1 else nb_frames
        frame_ranges.append((start, end))
    
    print(f"\n线程分配:")
    for i, (start, end) in enumerate(frame_ranges):
        print(f"  线程 {i+1}: 帧 {start}-{end-1} ({end-start} 帧)")
    
    # 使用线程池并行处理
    total_imu = 0
    all_timestamps = set()
    completed_frames = [0]
    lock = threading.Lock()
    
    def update_progress(result):
        with lock:
            completed_frames[0] += 1
            progress = (completed_frames[0] / num_threads) * 100
            print(f"\r完成进度: {progress:.1f}% ({completed_frames[0]}/{num_threads} 个线程)", end='')
    
    with ThreadPoolExecutor(max_workers=num_threads) as executor:
        futures = []
        
        for thread_id, (start, end) in enumerate(frame_ranges):
            future = executor.submit(process_frame_range, svo_path, start, end, thread_id)
            futures.append(future)
        
        # 收集结果
        for future in as_completed(futures):
            try:
                imu_count, timestamps = future.result()
                total_imu += imu_count
                # 合并时间戳（用于去重检查，虽然线程间一般不会重复）
                all_timestamps.update(timestamps)
                update_progress(future)
            except Exception as e:
                print(f"\n线程处理错误: {e}")
    
    print(f"\r完成进度: 100.0% ({num_threads}/{num_threads} 个线程)")
    
    # 使用去重后的时间戳数量作为最终结果
    final_imu_count = len(all_timestamps)
    
    # 计算统计信息
    duration_sec = nb_frames / fps if fps > 0 else 0
    avg_imu_per_frame = final_imu_count / nb_frames if nb_frames > 0 else 0
    avg_imu_rate = final_imu_count / duration_sec if duration_sec > 0 else 0
    print(f"\n{'='*60}")
    print(f"SVO文件信息: {svo_path}")
    print(f"{'='*60}")
    print(f"相机型号: {camera_info.camera_model}")
    print(f"序列号: {camera_info.serial_number}")
    print(f"固件版本: {camera_info.camera_configuration.firmware_version}")
    print(f"分辨率: {camera_info.camera_configuration.resolution.width}x{camera_info.camera_configuration.resolution.height}")
    print(f"帧率: {fps} FPS")
    print(f"总帧数: {nb_frames}")
    print(f"\n{'='*60}")
    print(f"IMU数据统计（完整扫描 - 精确值）")
    print(f"{'='*60}")
    print(f"总IMU数据量: {final_imu_count:,}")
    print(f"平均每帧IMU数: {avg_imu_per_frame:.2f}")
    print(f"视频时长: {duration_sec:.2f} 秒")
    print(f"平均IMU采样率: {avg_imu_rate:.2f} Hz")
    print(f"{'='*60}\n")
    
    return True


def get_svo_info_quick(svo_path):
    """快速采样模式"""
    
    # 初始化参数
    init_params = sl.InitParameters()
    init_params.set_from_svo_file(svo_path)
    init_params.svo_real_time_mode = False
    init_params.depth_mode = sl.DEPTH_MODE.NONE
    
    # 打开相机
    zed = sl.Camera()
    err = zed.open(init_params)
    if err != sl.ERROR_CODE.SUCCESS:
        print(f"错误: 无法打开SVO文件 - {repr(err)}")
        return None
    
    # 获取基本信息
    nb_frames = zed.get_svo_number_of_frames()
    camera_info = zed.get_camera_information()
    fps = camera_info.camera_configuration.fps
    
    print(f"\n{'='*60}")
    print(f"SVO文件信息: {svo_path}")
    print(f"{'='*60}")
    print(f"相机型号: {camera_info.camera_model}")
    print(f"序列号: {camera_info.serial_number}")
    print(f"固件版本: {camera_info.camera_configuration.firmware_version}")
    print(f"分辨率: {camera_info.camera_configuration.resolution.width}x{camera_info.camera_configuration.resolution.height}")
    print(f"帧率: {fps} FPS")
    print(f"总帧数: {nb_frames}")
    
    # 使用分布式采样统计IMU数据
    print(f"\n正在统计IMU数据（快速采样模式）...")
    
    runtime = sl.RuntimeParameters()
    
    # 采样策略：在视频的不同位置采样多个区间
    sample_frames_per_interval = 50
    num_intervals = 5
    total_sample_frames = sample_frames_per_interval * num_intervals
    
    # 计算采样位置
    sample_positions = []
    for i in range(num_intervals):
        start_pos = int((nb_frames - sample_frames_per_interval) * i / (num_intervals - 1))
        sample_positions.append(start_pos)
    
    print(f"采样策略: {num_intervals}个区间 × {sample_frames_per_interval}帧 = {total_sample_frames}帧")
    
    total_sample_imu = 0
    saved_timestamps = set()
    
    for interval_idx, start_pos in enumerate(sample_positions):
        print(f"\r采样区间 {interval_idx + 1}/{num_intervals} (帧 {start_pos}-{start_pos + sample_frames_per_interval})...", end='')
        
        # 跳转到采样位置
        zed.set_svo_position(start_pos)
        
        # 清空缓存
        zed.grab(runtime)
        temp_sensor = sl.SensorsData()
        while zed.get_sensors_data(temp_sensor, sl.TIME_REFERENCE.CURRENT) == sl.ERROR_CODE.SUCCESS:
            pass
        
        previous_timestamp_ns = None
        
        # 采样这个区间
        for frame_offset in range(sample_frames_per_interval):
            if zed.grab(runtime) == sl.ERROR_CODE.SUCCESS:
                # 获取当前帧时间戳
                image_timestamp = zed.get_timestamp(sl.TIME_REFERENCE.IMAGE)
                current_timestamp_ns = image_timestamp.get_nanoseconds()
                
                # 获取该帧的IMU数据
                imu_time_lower = previous_timestamp_ns if previous_timestamp_ns is not None else 0
                
                while True:
                    sensor_data = sl.SensorsData()
                    status = zed.get_sensors_data(sensor_data, sl.TIME_REFERENCE.CURRENT)
                    
                    if status != sl.ERROR_CODE.SUCCESS:
                        break
                    
                    imu_data = sensor_data.get_imu_data()
                    if imu_data.is_available:
                        imu_ts = imu_data.timestamp.get_nanoseconds()
                        
                        # 避免重复统计
                        if imu_ts in saved_timestamps:
                            break
                        
                        # 检查是否超出当前帧范围
                        if imu_ts > current_timestamp_ns + 10_000_000:  # 10ms容差
                            break
                        
                        if imu_ts >= imu_time_lower:
                            total_sample_imu += 1
                            saved_timestamps.add(imu_ts)
                    else:
                        break
                
                previous_timestamp_ns = current_timestamp_ns
    
    print(f"\r采样完成: 共采样 {total_sample_frames} 帧，获得 {total_sample_imu} 个IMU数据")
    
    # 估算总IMU数据量
    avg_per_frame = total_sample_imu / total_sample_frames if total_sample_frames > 0 else 0
    estimated_total_imu = int(avg_per_frame * nb_frames)
    
    # 计算统计信息
    duration_sec = nb_frames / fps if fps > 0 else 0
    avg_imu_rate = estimated_total_imu / duration_sec if duration_sec > 0 else 0
    
    print(f"\n{'='*60}")
    print(f"IMU数据统计（基于 {total_sample_frames} 帧采样估算）")
    print(f"{'='*60}")
    print(f"估算总IMU数据量: {estimated_total_imu:,}")
    print(f"平均每帧IMU数: {avg_per_frame:.2f}")
    print(f"视频时长: {duration_sec:.2f} 秒")
    print(f"估算平均IMU采样率: {avg_imu_rate:.2f} Hz")
    print(f"{'='*60}")
    print(f"\n提示: 使用 --full-scan 参数可获得精确统计（需要更长时间）")
    print(f"{'='*60}\n")
    
    zed.close()
    return True


def main():
    parser = argparse.ArgumentParser(description="快速查看SVO2文件信息")
    parser.add_argument('input_svo', type=str, help='SVO文件路径')
    parser.add_argument('--full-scan', action='store_true', 
                       help='完整扫描所有帧以获得精确IMU数据量（使用多线程加速）')
    parser.add_argument('--threads', type=int, default=4,
                       help='完整扫描时使用的线程数（默认: 4）')
    
    args = parser.parse_args()
    
    if args.full_scan:
        print(f"完整扫描模式 - 使用 {args.threads} 个线程并行处理")
        get_svo_info_full_scan(args.input_svo, args.threads)
    else:
        get_svo_info_quick(args.input_svo)


if __name__ == "__main__":
    main()

# 使用示例:
# 快速模式（采样估算）:
# python svo_info.py ../2/ZEDX_SN41045583.svo2
#
# 完整扫描模式（精确统计，4线程）:
# python svo_info.py ../2/ZEDX_SN41045583.svo2 --full-scan
#
# 完整扫描模式（精确统计，8线程）:
# python svo_info.py ../2/ZEDX_SN41045583.svo2 --full-scan --threads 8
# python ./Main/svo_info.py  ./水池第三次/1/ZEDX_SN45603430.svo2 --full-scan