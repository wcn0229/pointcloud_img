import socket
import struct
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend to avoid X11 issues
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D  # Import 3D plotting tool
import time
import threading
import shutil

class PointCloudClient:
    def __init__(self, server_host='127.0.0.1', server_port=9988):
        self.server_host = server_host
        self.server_port = server_port
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Set non-blocking timeout for graceful exit and to avoid thread accumulation due to blocking
        self.socket.settimeout(1.0)
        
        # Increase UDP receive buffer size to 10MB
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 10*1024*1024)
        
        self.running = False
        self.points_buffer = []
        self.lock = threading.Lock()
        self.heartbeat_thread = None
        self.heartbeat_started = False
        # Data idle detection; automatically stop heartbeat thread if no data for a long time
        self.last_data_time = None
        self.idle_timeout = 5.0  # seconds
        # Fixed time window: starting from the first point's gps_time, 0.15 seconds per window
        self.window_duration = 0.15
        self.window_points = []
        self.window_start_time = None
        # Duration to skip after generating an image (seconds) and the cutoff gps time
        self.skip_duration = 3 
        self.skip_until_gps = None
        
    def send_heartbeat(self):
        """Send heartbeat data to keep the connection alive"""
        try:
            while self.running:
                # If no data is received for a long time, stop the heartbeat thread and wait for data reception to restart it
                if self.last_data_time is None or (time.time() - self.last_data_time) > self.idle_timeout:
                    print("Heartbeat idle timeout, stopping heartbeat thread")
                    break
                try:
                    # Send heartbeat data
                    heartbeat_data = f"HEARTBEAT_{int(time.time())}".encode('utf-8')
                    self.socket.sendto(heartbeat_data, (self.server_host, self.server_port))
                    print(f"Sent heartbeat: {heartbeat_data.decode()}")
                except Exception as e:
                    print(f"Failed to send heartbeat: {e}")
                
                # Wait for 1 second
                time.sleep(1)
        finally:
            # Reset flag when thread exits to facilitate restart when data is received
            self.heartbeat_started = False
        
    def start_heartbeat(self):
        """Start the heartbeat thread"""
        if self.heartbeat_thread is not None and self.heartbeat_thread.is_alive():
            print("Heartbeat thread is already running, skipping duplicate start")
            return
        self.heartbeat_thread = threading.Thread(target=self.send_heartbeat, daemon=True)
        self.heartbeat_thread.start()
        self.heartbeat_started = True
        print("Heartbeat thread started")
        
    def connect_to_server(self):
        """Connect to the server"""
        try:
            # Send connection request
            self.socket.sendto(b'CONNECT', (self.server_host, self.server_port))
            
            print(f"Connected to server {self.server_host}:{self.server_port}")
            return True
        except Exception as e:
            print(f"Failed to connect to server: {e}")
            return False
    
    def unpack_point_cloud(self, data):
        """Unpack point cloud data"""
        points = []
        point_size = struct.calcsize('dffff')  # double + 4*float
        
        for i in range(0, len(data), point_size):
            if i + point_size <= len(data):
                point_data = data[i:i + point_size]
                gps_time, x, y, z, intensity = struct.unpack('dffff', point_data)
                points.append({
                    'gps_time': gps_time,
                    'x': x,
                    'y': y,
                    'z': z,
                    'intensity': intensity
                })
        
        return points
    
    def receive_point_cloud(self):
        """Receive point cloud data; split into continuous 0.15-second fixed windows based on the first point's gps_time, generate one image per window"""
        try:
            # Receive total number of chunks
            chunks_data, addr = self.socket.recvfrom(4)
            total_chunks = struct.unpack('I', chunks_data)[0]
            # Update last data timestamp
            self.last_data_time = time.time()
            # Start heartbeat thread after first successful data reception to avoid background thread sending when no server is available
            if not self.heartbeat_started and self.running:
                self.start_heartbeat()
            
            all_points = []
            current_chunk_data_size = 0  # Kept for statistics
            
            # Receive each chunk
            for chunk_index in range(total_chunks):
                # Receive chunk index
                chunk_idx_data, addr = self.socket.recvfrom(4)
                chunk_idx = struct.unpack('I', chunk_idx_data)[0]
                
                # Receive data length
                length_data, addr = self.socket.recvfrom(4)
                length = struct.unpack('I', length_data)[0]
                
                # Receive point cloud data
                data, addr = self.socket.recvfrom(length)
                
                # Unpack data
                chunk_points = self.unpack_point_cloud(data)
                # Update last data timestamp
                self.last_data_time = time.time()
                all_points.extend(chunk_points)
                current_chunk_data_size += len(data)
                
                if chunk_points:
                    first_gps = chunk_points[0]['gps_time']
                    last_gps = chunk_points[-1]['gps_time']
                    print(f"Received chunk {chunk_idx+1}/{total_chunks}, containing {len(chunk_points)} points, data size: {len(data)} bytes, gps_time range: {first_gps:.6f} ~ {last_gps:.6f}")
                else:
                    print(f"Received chunk {chunk_idx+1}/{total_chunks}, containing 0 points, data size: {len(data)} bytes")

                # Aggregate points into fixed 0.15-second windows and output
                for pt in chunk_points:
                    # If in skip period, skip data within 3 seconds
                    if self.skip_until_gps is not None:
                        if pt['gps_time'] < self.skip_until_gps:
                            continue
                        else:
                            # Exceeded skip cutoff time, reset skip state and reopen window
                            self.skip_until_gps = None
                            self.window_start_time = None
                            self.window_points = []
                    if self.window_start_time is None:
                        self.window_start_time = pt['gps_time']
                        self.window_points = []
                    # If still within current window
                    if pt['gps_time'] - self.window_start_time < self.window_duration:
                        self.window_points.append(pt)
                    else:
                        # Close current window and output
                        if self.window_points:
                            with self.lock:
                                self.points_buffer = list(self.window_points)
                            window_start = self.window_start_time if self.window_start_time is not None else self.window_points[0]['gps_time']
                            window_end = self.window_points[-1]['gps_time']
                            duration = window_end - window_start
                            print(f"Generating window image, gps_time range: {window_start:.6f} ~ {window_end:.6f}, duration: {duration:.6f}s, point count: {len(self.window_points)}")
                            success = self.create_point_cloud_image(self.window_points, f'pointcloud_3d_copy.png')
                            if success:
                                # Move temporary file to final filename
                                try:
                                    shutil.move('pointcloud_3d_copy.png', 'pointcloud_3d.png')
                                    print("Image generated and moved successfully")
                                except Exception as e:
                                    print(f"Failed to move image file: {e}")
                            else:
                                print("Image generation failed")
                            # Set skip period: skip 3 seconds of data after generating an image (based on gps_time)
                            self.skip_until_gps = window_end + self.skip_duration
                            print(f"Skipping {self.skip_duration}s data after generation, cutoff gps_time: {self.skip_until_gps:.6f}")
                        # Open new window, start from current point
                        self.window_start_time = None
                        self.window_points = []
                # Note: A chunk may end in the middle of a window, keep self.window_points waiting for subsequent points to complete
            
            print(f"Reception complete, received {len(all_points)} points in total (this frame), window will continue across frames")
            return all_points
            
        except socket.timeout:
            # No data timeout, return None to let the upper loop continue without creating new threads
            return None
        except Exception as e:
            print(f"Error receiving data: {e}")
            return None
    
    def create_point_cloud_image(self, points, filename='pointcloud_3d.png'):
        """Convert point cloud data to image"""
        if not points:
            print("No point cloud data to render")
            return False
        
        try:
            # Extract coordinates and intensities
            x_coords = [p['x'] for p in points]
            y_coords = [p['y'] for p in points]
            z_coords = [p['z'] for p in points]
            intensities = [p['intensity'] for p in points]
            
            # Try to create 3D plot (no fallback to 2D)
            try:
                fig = plt.figure(figsize=(12, 8), facecolor='black')
                ax = fig.add_subplot(111, projection='3d')
                ax.set_facecolor('black')
                
                # Plot scatter, color based on intensity (grayscale)
                scatter = ax.scatter(x_coords, y_coords, z_coords, 
                                   c=intensities, cmap='gray', 
                                   s=0.1, alpha=0.7)
                
                # Set labels and title
                ax.set_xlabel('X')
                ax.set_ylabel('Y')
                ax.set_zlabel('Z')
                ax.set_title(f'Point Cloud Visualization (3D) - {len(points)} points')
                
                # Hide axes and axis box
                ax.set_xticks([])
                ax.set_yticks([])
                ax.set_zticks([])
                # Hide axis box
                ax._axis3don = False
                
                # Add colorbar
                cbar = plt.colorbar(scatter)
                cbar.set_label('Intensity')
                
                # Set axis limits
                ax.set_xlim(min(x_coords) - 0.5, max(x_coords) + 0.5)
                ax.set_ylim(min(y_coords) - 0.5, max(y_coords) + 0.5)
                ax.set_zlim(min(z_coords) - 0.5, max(z_coords) + 0.5)
                
                print("Generating image using 3D visualization")
                
            except Exception as e:
                print(f"3D plotting failed: {e}")
                plt.close()
                return False
            
            # Save image
            plt.tight_layout()
            plt.savefig(filename, dpi=300, bbox_inches='tight')
            plt.close()
            
            print(f"Point cloud image saved as {filename}")
            return True
            
        except Exception as e:
            print(f"Error generating image: {e}")
            plt.close()  # Ensure figure is closed
            return False
    
    def start(self):
        """Start the client"""
        try:
            if not self.connect_to_server():
                return
            
            self.running = True
            print("Starting to receive point cloud data...")
            print(f"Fixed window: {self.window_duration}s per window, split by first point's gps_time, generating PNG images per window")
            
            frame_count = 0
            while self.running:
                try:
                    # Receive point cloud data
                    points = self.receive_point_cloud()
                    
                    if points:
                        frame_count += 1
                        print(f"Frame {frame_count} point cloud data processed")
                    else:
                        # If no data received, continue to next iteration
                        continue
                        
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    print(f"Client running error: {e}")
                    time.sleep(1)
                    
        except Exception as e:
            print(f"Failed to start client: {e}")
        finally:
            self.socket.close()
            print("Client closed")
    
    def stop(self):
        """Stop the client"""
        self.running = False
        self.last_data_time = None
        # Wait for heartbeat thread to finish to avoid background thread accumulation due to repeated starts
        if self.heartbeat_thread is not None:
            self.heartbeat_thread.join(timeout=2.0)
            self.heartbeat_thread = None

if __name__ == "__main__":
    client = PointCloudClient()
    try:
        client.start()
    except KeyboardInterrupt:
        print("\nClosing client...")
        client.stop()