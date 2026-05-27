import os
import subprocess
import threading
import json
import time
import shutil
import re
from flask import Flask, render_template, request, jsonify, send_file

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'workspace')
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

workspaces = {}

def init_workspace(name):
    if name not in workspaces:
        workspaces[name] = {
            "status": "idle",
            "message": "",
            "percentage": 0,
            "current_step": 0,
            "total_steps": 4,
            "logs": [],
            "threads": [],
            "processes": [],
            "auto_create": True,
            "cancel_flag": False
        }
    # Reset tracking vars
    workspaces[name]["threads"] = []
    workspaces[name]["processes"] = []
    workspaces[name]["cancel_flag"] = False
    return workspaces[name]

def log_msg(ws_name, msg):
    if ws_name in workspaces:
        workspaces[ws_name]["logs"].append(msg)
        if len(workspaces[ws_name]["logs"]) > 5000:
            workspaces[ws_name]["logs"] = workspaces[ws_name]["logs"][-5000:]

def get_audio_duration(mp3_path):
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", mp3_path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return 0
    return float(result.stdout.strip())

def kill_processes(ws_name):
    if ws_name in workspaces:
        workspaces[ws_name]["cancel_flag"] = True
        for p in workspaces[ws_name]["processes"]:
            try:
                p.kill()
            except:
                pass
        workspaces[ws_name]["processes"] = []
        workspaces[ws_name]["status"] = "idle"
        workspaces[ws_name]["message"] = "Cancelled."

def extract_chunk(ws_name, thread_id, start_frame, count, scale, swf_path, chunk_dir):
    ws = workspaces[ws_name]
    ruffle_bin = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'ruffle_exporter')
    
    cmd = [
        ruffle_bin,
        "--skipframes", str(start_frame),
        "--frames", str(count),
        "--force-play",
        "--scale", str(scale),
        swf_path,
        chunk_dir
    ]
    
    process = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    ws["processes"].append(process)
    
    while True:
        if ws["cancel_flag"]:
            process.kill()
            break
            
        line = process.stderr.readline()
        if not line:
            break
            
        line_str = line.strip()
        if "__JSON_PROGRESS__:" in line_str:
            try:
                json_str = line_str.split("__JSON_PROGRESS__:")[1].strip()
                data = json.loads(json_str)
                perc = min(100, int((data["current"] / data["total"]) * 100))
                ws["threads"][thread_id]["percentage"] = perc
                ws["threads"][thread_id]["status"] = f"Extracting ({perc}%)"
                
                # Update global percentage based on average thread progress
                total_perc = sum(t["percentage"] for t in ws["threads"])
                ws["percentage"] = min(100, int(total_perc / len(ws["threads"])))
            except:
                pass
        else:
            if line_str:
                log_msg(ws_name, f"[Worker {thread_id}] {line_str}")
                
    process.wait()
    return process.returncode == 0

def encode_chunk(ws_name, thread_id, chunk_dir, segment_out, fps=15):
    ws = workspaces[ws_name]
    
    files = sorted([f for f in os.listdir(chunk_dir) if f.endswith('.png')])
    if not files:
        return False
        
    sample = files[0]
    pad = len(sample.split('.')[0])
    start_num = int(sample.split('.')[0])
    
    cmd = [
        "ffmpeg", "-y", "-framerate", str(fps),
        "-start_number", str(start_num),
        "-i", os.path.join(chunk_dir, f"%0{pad}d.png"),
        "-c:v", "libx265", "-crf", "28", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-an", segment_out
    ]
    
    process = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    ws["processes"].append(process)
    
    total_frames = len(files)
    
    while True:
        if ws["cancel_flag"]:
            process.kill()
            break
            
        line = process.stderr.readline()
        if not line:
            break
            
        line_str = line.strip()
        if "frame=" in line_str:
            try:
                match = re.search(r'frame=\s*(\d+)', line_str)
                if match:
                    current = int(match.group(1))
                    perc = min(100, int((current / total_frames) * 100))
                    ws["threads"][thread_id]["percentage"] = perc
                    ws["threads"][thread_id]["status"] = f"Encoding ({perc}%)"
                    
                    # Update global percentage based on average thread progress
                    total_perc = sum(t["percentage"] for t in ws["threads"])
                    ws["percentage"] = min(100, int(total_perc / len(ws["threads"])))
            except:
                pass
        else:
            if line_str:
                log_msg(ws_name, f"[Worker {thread_id}] {line_str}")
                
    process.wait()
    return process.returncode == 0

def process_video(ws_name, swf_path, mp3_path, scale, num_threads, out_video, start_frame, end_frame, auto_create, vmix_export):
    ws = init_workspace(ws_name)
    ws["auto_create"] = auto_create
    
    try:
        ws["status"] = "extracting"
        ws["message"] = "Extracting frames..."
        ws["percentage"] = 0
        ws["current_step"] = 1
        ws["logs"] = ["Starting parallel extraction..."]
        
        count = end_frame - start_frame + 1
        if count <= 0:
            raise Exception("Invalid frame range.")
            
        # Ensure we don't spawn more threads than frames
        num_threads = min(num_threads, count)
            
        chunk_size = count // num_threads
        remainder = count % num_threads
        
        frames_dir = os.path.join(app.config['UPLOAD_FOLDER'], ws_name, 'frames')
        if os.path.exists(frames_dir):
            shutil.rmtree(frames_dir)
        os.makedirs(frames_dir, exist_ok=True)
        
        threads_list = []
        ws["threads"] = []
        
        results = [False] * num_threads
        def worker(tid, st, cn, cd):
            results[tid] = extract_chunk(ws_name, tid, st, cn, scale, swf_path, cd)
            
        curr_start = start_frame
        for i in range(num_threads):
            ws["threads"].append({"id": i, "percentage": 0, "status": "Starting..."})
            cn = chunk_size + (1 if i < remainder else 0)
            chunk_dir = os.path.join(frames_dir, f"chunk_{i}")
            os.makedirs(chunk_dir, exist_ok=True)
            
            t = threading.Thread(target=worker, args=(i, curr_start, cn, chunk_dir))
            threads_list.append(t)
            t.start()
            curr_start += cn
            
        for t in threads_list:
            t.join()
            
        if ws["cancel_flag"]:
            return
            
        if not all(results):
            raise Exception("One or more extraction threads failed.")
            
        if not auto_create:
            ws["status"] = "paused"
            ws["message"] = "Extraction complete. Waiting to create video."
            ws["percentage"] = 100
            ws["resume_config"] = {
                "num_threads": num_threads,
                "frames_dir": frames_dir,
                "mp3_path": mp3_path,
                "out_video": out_video,
                "vmix_export": vmix_export
            }
            return
            
        resume_video_creation(ws_name, num_threads, frames_dir, mp3_path, out_video, vmix_export)
        
    except Exception as e:
        ws["status"] = "error"
        ws["message"] = str(e)
        ws["percentage"] = 0
        log_msg(ws_name, f"ERROR: {str(e)}")

def resume_video_creation(ws_name, num_threads, frames_dir, mp3_path, out_video, vmix_export):
    ws = workspaces[ws_name]
    try:
        ws["status"] = "encoding"
        ws["message"] = "Encoding video segments..."
        ws["percentage"] = 0
        ws["current_step"] = 2
        
        segments_dir = os.path.join(frames_dir, "segments")
        os.makedirs(segments_dir, exist_ok=True)
        
        threads_list = []
        results = [False] * num_threads
        
        for i in range(num_threads):
            ws["threads"][i]["percentage"] = 0
            ws["threads"][i]["status"] = "Starting encode..."
            
        def enc_worker(tid, cd, so):
            results[tid] = encode_chunk(ws_name, tid, cd, so)
            
        for i in range(num_threads):
            chunk_dir = os.path.join(frames_dir, f"chunk_{i}")
            segment_out = os.path.join(segments_dir, f"segment_{i:04d}.mp4")
            t = threading.Thread(target=enc_worker, args=(i, chunk_dir, segment_out))
            threads_list.append(t)
            t.start()
            
        for t in threads_list:
            t.join()
            
        if ws["cancel_flag"]:
            return
            
        if not all(results):
            raise Exception("One or more encoding threads failed.")
            
        ws["status"] = "muxing"
        ws["message"] = "Concatenating and Muxing..."
        ws["current_step"] = 3
        ws["threads"] = []
        
        concat_list = os.path.join(segments_dir, "concat.txt")
        with open(concat_list, "w") as f:
            for i in range(num_threads):
                segment_out = os.path.join(segments_dir, f"segment_{i:04d}.mp4")
                # Fix path format for ffmpeg concat on windows/wsl
                # Use absolute paths properly formatted or relative paths
                f.write(f"file '{os.path.abspath(segment_out)}'\n")
                
        concat_no_audio = os.path.join(segments_dir, "concat_no_audio.mp4")
        concat_cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
            "-c", "copy", concat_no_audio
        ]
        log_msg(ws_name, "Concatenating segments...")
        subprocess.run(concat_cmd, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        
        log_msg(ws_name, "Muxing final audio...")
        if vmix_export:
            mux_cmd = [
                "ffmpeg", "-y",
                "-i", concat_no_audio,
                "-i", mp3_path,
                "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                out_video
            ]
        else:
            mux_cmd = [
                "ffmpeg", "-y",
                "-i", concat_no_audio,
                "-i", mp3_path,
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                out_video
            ]
            
        mux_process = subprocess.Popen(mux_cmd, stderr=subprocess.PIPE, text=True)
        ws["processes"].append(mux_process)
        while True:
            if ws["cancel_flag"]:
                mux_process.kill()
                break
            line = mux_process.stderr.readline()
            if not line: break
            if line.strip(): log_msg(ws_name, line.strip())
        mux_process.wait()
        
        if ws["cancel_flag"]: return
        if mux_process.returncode != 0:
            raise Exception("Final muxing failed.")
            
        ws["status"] = "done"
        ws["message"] = "Processing complete!"
        ws["percentage"] = 100
        
    except Exception as e:
        ws["status"] = "error"
        ws["message"] = str(e)
        ws["percentage"] = 0
        log_msg(ws_name, f"ERROR: {str(e)}")


@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload_and_start', methods=['POST'])
def upload_and_start():
    ws_name = request.form.get('workspace', 'default').strip()
    if not ws_name: ws_name = 'default'
    
    ws = init_workspace(ws_name)
    if ws["status"] in ["extracting", "encoding", "muxing"]:
        return jsonify({"error": "A process is already running in this workspace."}), 400
        
    swf_file = request.files.get('swf')
    mp3_file = request.files.get('mp3')
    scale = request.form.get('scale', 1.0)
    threads = int(request.form.get('threads', 6))
    auto_create = request.form.get('auto_create') == 'true'
    vmix_export = request.form.get('vmix_export') == 'true'
    
    if not swf_file or not mp3_file:
        return jsonify({"error": "Both SWF and MP3 files are required."}), 400
        
    ws_dir = os.path.join(app.config['UPLOAD_FOLDER'], ws_name)
    os.makedirs(ws_dir, exist_ok=True)
    
    swf_path = os.path.join(ws_dir, 'input.swf')
    mp3_path = os.path.join(ws_dir, 'input.mp3')
    out_video = os.path.join(ws_dir, 'output.mp4')
    
    swf_file.save(swf_path)
    mp3_file.save(mp3_path)
        
    start_frame = int(request.form.get('start_frame', 0))
    end_frame = request.form.get('end_frame', '')
    if end_frame == '':
        duration = get_audio_duration(mp3_path)
        end_frame = int(duration * 15 + 0.5)
    else:
        end_frame = int(end_frame)
        
    thread = threading.Thread(target=process_video, args=(ws_name, swf_path, mp3_path, float(scale), threads, out_video, start_frame, end_frame, auto_create, vmix_export))
    thread.daemon = True
    thread.start()
    
    return jsonify({"success": True, "workspace": ws_name})

@app.route('/resume_creation', methods=['POST'])
def handle_resume():
    ws_name = request.form.get('workspace', 'default')
    if ws_name not in workspaces or workspaces[ws_name]["status"] != "paused":
        return jsonify({"error": "Workspace is not paused."}), 400
        
    cfg = workspaces[ws_name]["resume_config"]
    thread = threading.Thread(target=resume_video_creation, args=(ws_name, cfg["num_threads"], cfg["frames_dir"], cfg["mp3_path"], cfg["out_video"], cfg["vmix_export"]))
    thread.daemon = True
    thread.start()
    
    return jsonify({"success": True})

@app.route('/cancel', methods=['POST'])
def handle_cancel():
    ws_name = request.form.get('workspace', 'default')
    kill_processes(ws_name)
    return jsonify({"success": True})

@app.route('/progress')
def progress():
    ws_name = request.args.get('workspace', 'default')
    if ws_name not in workspaces:
        return jsonify({"status": "idle"})
    ws = workspaces[ws_name]
    return jsonify({
        "status": ws["status"],
        "message": ws["message"],
        "percentage": ws["percentage"],
        "current_step": ws["current_step"],
        "total_steps": ws["total_steps"],
        "logs": ws["logs"],
        "threads": ws.get("threads", []),
        "auto_create": ws.get("auto_create", True)
    })

@app.route('/analyze', methods=['POST'])
def analyze():
    ws_name = request.form.get('workspace', 'default').strip()
    if not ws_name: ws_name = 'default'
    ws_dir = os.path.join(app.config['UPLOAD_FOLDER'], ws_name)
    os.makedirs(ws_dir, exist_ok=True)
    
    swf_file = request.files.get('swf')
    mp3_file = request.files.get('mp3')
    scale = request.form.get('scale', 1.0)
    
    swf_path = os.path.join(ws_dir, 'input.swf')
    mp3_path = os.path.join(ws_dir, 'input.mp3')
    
    if swf_file: swf_file.save(swf_path)
    if mp3_file: mp3_file.save(mp3_path)
        
    duration = get_audio_duration(mp3_path)
    total_frames = int(duration * 15 + 0.5)
    
    preview_png = os.path.join(ws_dir, 'preview.png')
    if os.path.exists(preview_png): os.remove(preview_png)
    
    ruffle_bin = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'ruffle_exporter')
    cmd = [ruffle_bin, "--skipframes", "100", "--frames", "1", "--force-play", "--scale", str(scale), swf_path, preview_png]
    subprocess.run(cmd, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    
    return jsonify({
        "max_frames": total_frames,
        "preview_url": f"/preview_image?workspace={ws_name}&t={time.time()}",
        "audio_url": f"/preview_audio?workspace={ws_name}&t={time.time()}"
    })

@app.route('/preview_image')
def preview_image():
    ws_name = request.args.get('workspace', 'default')
    preview_png = os.path.join(app.config['UPLOAD_FOLDER'], ws_name, 'preview.png')
    if os.path.exists(preview_png): return send_file(preview_png)
    return "Preview not found", 404

@app.route('/preview_audio')
def preview_audio():
    ws_name = request.args.get('workspace', 'default')
    mp3_path = os.path.join(app.config['UPLOAD_FOLDER'], ws_name, 'input.mp3')
    if os.path.exists(mp3_path): return send_file(mp3_path)
    return "Audio not found", 404

@app.route('/download')
def download():
    ws_name = request.args.get('workspace', 'default')
    output_path = os.path.join(app.config['UPLOAD_FOLDER'], ws_name, 'output.mp4')
    if os.path.exists(output_path): return send_file(output_path, as_attachment=True)
    return "File not found", 404

if __name__ == '__main__':
    app.run(debug=True, threaded=True)
