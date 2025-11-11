from flask import Flask, render_template, request, redirect, url_for, jsonify
from flask_socketio import SocketIO, emit, join_room
import threading
import time
import uuid
from datetime import datetime, timedelta

app = Flask(__name__, static_folder='static')
app.secret_key = 'qr_scanner_secret_key'
socketio = SocketIO(app, cors_allowed_origins="*")

# 存储房间数据
rooms = {}
# 房间结构: {
#     room_id: {
#         'description': '房间描述',
#         'qr_code_url': '最新的二维码网址',
#         'last_update': datetime对象
#     }
# }

# 清理过期房间的函数
def cleanup_rooms():
    while True:
        current_time = datetime.now()
        expired_rooms = []
        
        for room_id, room_data in list(rooms.items()):
            # 房间过期时间延长到10分钟，避免因WebSocket断开而误删房间
            if current_time - room_data['last_update'] > timedelta(minutes=10):
                expired_rooms.append(room_id)
        
        for room_id in expired_rooms:
            del rooms[room_id]
            print(f"房间 {room_id} 已过期并被移除")
        
        time.sleep(60)  # 每60秒检查一次

# 启动清理线程
cleanup_thread = threading.Thread(target=cleanup_rooms, daemon=True)
cleanup_thread.start()

@app.route('/')
def index():
    """主页：展示所有活跃房间和创建新房间的选项"""
    active_rooms = [
        {'id': rid, 'description': rdata['description'], 'last_update': rdata['last_update'].strftime('%Y-%m-%d %H:%M:%S')}
        for rid, rdata in rooms.items()
    ]
    return render_template('index.html', rooms=active_rooms)

@app.route('/scan', methods=['GET', 'POST'])
def scan_page():
    """扫描页面：创建新房间"""
    if request.method == 'POST':
        # 创建新房间
        description = request.form['description']
        room_id = str(uuid.uuid4())[:8]  # 生成简短的唯一ID
        rooms[room_id] = {
            'description': description,
            'qr_code_url': '',
            'last_update': datetime.now()
        }
        return redirect(url_for('scan_room', room_id=room_id))
    
    return render_template('scan.html')

@app.route('/scan/<room_id>')
def scan_room(room_id):
    """特定房间的扫描页面"""
    if room_id not in rooms:
        return redirect(url_for('index'))
    
    room_data = rooms[room_id]
    return render_template('scan_room.html', room_id=room_id, room_description=room_data['description'])

@app.route('/room/<room_id>')
def room_display(room_id):
    """展示特定房间的最新二维码"""
    if room_id not in rooms:
        return redirect(url_for('index'))
    
    room_data = rooms[room_id]
    return render_template('display.html', room_id=room_id, room_description=room_data['description'], qr_url=room_data['qr_code_url'])

@app.route('/api/update_qr', methods=['POST'])
def update_qr():
    """API: 更新房间的二维码URL"""
    data = request.json
    room_id = data.get('room_id')
    qr_url = data.get('qr_url')
    
    if room_id in rooms:
        rooms[room_id]['qr_code_url'] = qr_url
        rooms[room_id]['last_update'] = datetime.now()
        
        # 通过WebSocket广播更新
        print(f"开始广播二维码更新: 房间 {room_id}, 内容: {qr_url}")
        socketio.emit('qr_updated', {
            'room_id': room_id,
            'qr_url': qr_url,
            'last_update': rooms[room_id]['last_update'].isoformat()
        }, room=room_id)
        
        print(f"二维码已更新并广播: 房间 {room_id}, 内容: {qr_url}")
        return jsonify({'success': True})
    
    return jsonify({'success': False, 'error': '房间不存在'}), 404

# WebSocket事件处理
@socketio.on('connect')
def handle_connect():
    """客户端连接时触发"""
    print(f"客户端已连接: {request.sid}")

@socketio.on('join_room')
def handle_join_room(data):
    room_id = data.get('room_id')
    if room_id in rooms:
        # 将客户端加入房间
        join_room(room_id)
        socketio.emit('room_joined', {'room_id': room_id}, room=request.sid)
        socketio.emit('qr_status', {
            'qr_url': rooms[room_id]['qr_code_url'],
            'last_update': rooms[room_id]['last_update'].isoformat()
        }, room=request.sid)
    else:
        socketio.emit('room_not_found', {'room_id': room_id}, room=request.sid)

@socketio.on('disconnect')
def handle_disconnect():
    """客户端断开连接时触发"""
    print(f"客户端已断开: {request.sid}")



@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=2007, debug=True)