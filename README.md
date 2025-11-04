# Point Cloud Visualization Client

A Python client application for receiving, processing, and visualizing 3D point cloud data over UDP. This application connects to a point cloud server, receives data in chunks, and generates 3D visualizations as PNG images.

## Features

- **UDP Communication**: Receives point cloud data from a server using UDP protocol
- **Heartbeat Mechanism**: Maintains connection with the server using a heartbeat system
- **Data Windowing**: Processes point cloud data in fixed time windows based on GPS timestamps
- **3D Visualization**: Creates high-quality 3D scatter plots of point cloud data with intensity-based coloring
- **Automatic Image Generation**: Saves visualizations as PNG files with configurable settings
- **Graceful Handling**: Includes timeout mechanisms and error handling for robust operation

## Requirements

- Python 3.6+
- matplotlib
- mpl_toolkits.mplot3d (included with matplotlib)
- socket (standard library)
- struct (standard library)
- threading (standard library)
- time (standard library)
- shutil (standard library)

## Installation

1. Ensure Python 3.6+ is installed on your system
2. Install required dependencies:

```bash
pip install matplotlib
```

3. Clone or download this repository to your local machine

## Usage

1. Ensure the point cloud server is running and accessible
2. Run the client application:

```bash
python pointcloud_images.py
```

By default, the client will attempt to connect to a server at `127.0.0.1:9988`. To modify these settings, edit the initialization parameters in the code:

```python
client = PointCloudClient(server_host='your_server_ip', server_port=your_server_port)
```

## Configuration Options

The client can be configured by modifying the following parameters in the `__init__` method:

- `window_duration`: Duration of each time window in seconds (default: 0.15)
- `skip_duration`: Duration to skip after generating an image (default: 3 seconds)
- `idle_timeout`: Timeout for heartbeat thread when no data is received (default: 5 seconds)
- `socket.settimeout`: Socket timeout duration (default: 1.0 seconds)
- `socket.SO_RCVBUF`: UDP receive buffer size (default: 10MB)

## Output

The application generates PNG images of point cloud visualizations in the working directory. Images are created as `pointcloud_3d_copy.png` and then renamed to `pointcloud_3d.png` to ensure atomic file operations.

Console output includes detailed information about:
- Connection status
- Data reception progress
- Heartbeat activity
- Image generation status
- Error messages and exceptions

## Data Format

The client expects to receive point cloud data in a specific binary format:
- Each point consists of 24 bytes (double for GPS time + 4 floats for x, y, z coordinates + float for intensity)
- Data is sent in chunks with chunk metadata (index, length)

## License

This project is open-source and available for modification and distribution.

## Acknowledgments

- This application uses matplotlib for 3D visualization
- Designed for real-time point cloud data processing and visualization