#!/usr/bin/env python3
"""
Quality Monitoring Platform - Local Development Server
Runs without Docker for testing and demonstration
"""

import http.server
import socket
import socketserver
import os
import sys
import json
import time
import random
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

# Configuration
PORT = 3000
API_PORT = 8000
MQTT_PORT = 1883

class OperatorHandler(http.server.SimpleHTTPRequestHandler):
    """Custom handler for operator app"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory="frontend/operator-app", **kwargs)
    
    def end_headers(self):
        # Add CORS headers
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

class SimulationEngine:
    """Simulates edge gateway and scale data"""
    
    def __init__(self):
        self.running = False
        self.samples = []
        self.nominal_weight = 38.30
        self.current_lot = "C-2026-0622-014"
        self.machine_id = "CARD-07"
        self.shift = "B"
        self.sample_count = 0
        self.max_samples = 10
        
    def start(self):
        """Start simulation"""
        self.running = True
        print(f"[SIMULATION] Starting edge gateway simulator...")
        print(f"[SIMULATION] Machine: {self.machine_id}")
        print(f"[SIMULATION] Lot: {self.current_lot}")
        print(f"[SIMULATION] Nominal weight: {self.nominal_weight}g")
        print(f"[SIMULATION] Target samples: {self.max_samples}")
        print()
        
    def generate_sample(self):
        """Generate simulated weight reading"""
        # Simulate realistic weight variation (±0.3g)
        noise = random.gauss(0, 0.1)
        weight = self.nominal_weight + noise
        
        # Occasionally simulate problems
        if random.random() < 0.05:  # 5% chance of outlier
            weight += random.choice([-0.5, 0.5])
        
        return round(weight, 2)
    
    def calculate_quality(self, samples):
        """Calculate G% and CV%"""
        if not samples:
            return None
        
        n = len(samples)
        mean = sum(samples) / n
        variance = sum((s - mean) ** 2 for s in samples) / (n - 1) if n > 1 else 0
        sd = variance ** 0.5
        cv = (sd / mean) * 100 if mean > 0 else 0
        g = (mean / self.nominal_weight) * 100
        
        # Determine verdict
        if cv > 1.5:
            verdict = "FAIL"
        elif cv > 1.0:
            verdict = "WARNING"
        else:
            verdict = "PASS"
        
        return {
            'n': n,
            'mean': round(mean, 2),
            'sd': round(sd, 3),
            'cv': round(cv, 2),
            'g': round(g, 2),
            'verdict': verdict
        }
    
    def run(self):
        """Main simulation loop"""
        self.start()
        
        while self.running:
            # Generate weight
            weight = self.generate_sample()
            
            # Add to samples
            self.samples.append(weight)
            self.sample_count += 1
            
            # Calculate quality
            quality = self.calculate_quality(self.samples)
            
            # Display
            self.display_sample(weight, quality)
            
            # Wait before next sample
            time.sleep(2)
            
            # Auto-reset if reached max
            if self.sample_count >= self.max_samples:
                print(f"\n[SIMULATION] Lot complete! {self.sample_count} samples recorded.")
                print(f"[SIMULATION] Final quality: CV%={quality['cv']}%, G%={quality['g']}%, Verdict={quality['verdict']}")
                print(f"[SIMULATION] Starting new lot...\n")
                self.samples = []
                self.sample_count = 0
                time.sleep(3)
    
    def display_sample(self, weight, quality):
        """Display sample information"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        print(f"\r[{timestamp}] Sample #{self.sample_count:2d} | "
              f"Weight: {weight:6.2f}g | "
              f"G%: {quality['g']:6.2f}% | "
              f"CV%: {quality['cv']:5.2f}% | "
              f"{'✓ PASS' if quality['verdict'] == 'PASS' else '✗ FAIL' if quality['verdict'] == 'FAIL' else '⚠ WARNING'}",
              end='', flush=True)

class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def find_free_port(start_port, max_port=65535):
    """Find a free TCP port starting from start_port."""
    port = start_port
    while port <= max_port:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("", port))
                return port
            except OSError:
                port += 1
    raise RuntimeError("No free ports available")


class FrontendHandler(http.server.SimpleHTTPRequestHandler):
    """Custom handler for serving frontend files"""
    
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)
    
    def end_headers(self):
        # Add CORS headers
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()


class APIServer:
    """Simple API server for backend functionality"""
    
    def __init__(self, simulation):
        self.simulation = simulation
        self.samples_db = []
        self.api_port = API_PORT
        
    def start(self):
        """Start API server in background"""
        handler = self.create_handler()
        try:
            with ReusableTCPServer(("", self.api_port), handler) as httpd:
                print(f"[API] Server running on http://localhost:{self.api_port}")
                print(f"[API] Endpoints:")
                print(f"  - GET  /health")
                print(f"  - GET  /v1/samples")
                print(f"  - POST /v1/samples")
                print(f"  - GET  /v1/stats")
                print()
                httpd.serve_forever()
        except OSError as e:
            if getattr(e, 'winerror', None) == 10048 or e.errno == 98:
                fallback_port = find_free_port(self.api_port + 1)
                print(f"[API] Port {self.api_port} already in use; switching to port {fallback_port}")
                self.api_port = fallback_port
                with ReusableTCPServer(("", self.api_port), handler) as httpd:
                    print(f"[API] Server running on http://localhost:{self.api_port}")
                    print(f"[API] Endpoints:")
                    print(f"  - GET  /health")
                    print(f"  - GET  /v1/samples")
                    print(f"  - POST /v1/samples")
                    print(f"  - GET  /v1/stats")
                    print()
                    httpd.serve_forever()
            else:
                raise
    
    def create_handler(self):
        """Create request handler"""
        sim = self.simulation
        samples_db = self.samples_db
        
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                # Suppress default logging
                pass
            
            def do_GET(self):
                if self.path == '/health':
                    self.send_json(200, {
                        'status': 'healthy',
                        'timestamp': datetime.now().isoformat()
                    })
                
                elif self.path == '/v1/samples':
                    self.send_json(200, {
                        'samples': samples_db[-50:],  # Last 50 samples
                        'total': len(samples_db)
                    })
                
                elif self.path == '/v1/stats':
                    if sim.samples:
                        quality = sim.calculate_quality(sim.samples)
                        self.send_json(200, {
                            'machine_id': sim.machine_id,
                            'lot_id': sim.current_lot,
                            'shift': sim.shift,
                            'sample_count': sim.sample_count,
                            'max_samples': sim.max_samples,
                            'quality': quality,
                            'last_weight': sim.samples[-1] if sim.samples else None
                        })
                    else:
                        self.send_json(200, {
                            'message': 'No samples yet'
                        })
                
                else:
                    self.send_json(404, {'error': 'Not found'})
            
            def do_POST(self):
                if self.path == '/v1/samples':
                    content_length = int(self.headers.get('Content-Length', 0))
                    post_data = self.rfile.read(content_length)
                    
                    try:
                        data = json.loads(post_data.decode('utf-8'))
                        sample = {
                            'id': len(samples_db) + 1,
                            'timestamp': datetime.now().isoformat(),
                            **data
                        }
                        samples_db.append(sample)
                        
                        self.send_json(201, {
                            'status': 'success',
                            'sample': sample
                        })
                    except Exception as e:
                        self.send_json(400, {'error': str(e)})
                
                else:
                    self.send_json(404, {'error': 'Not found'})
            
            def send_json(self, status_code, data):
                self.send_response(status_code)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(data, indent=2).encode())
        
        return Handler

def start_frontend_server(port, directory):
    """Start a frontend server on specified port"""
    try:
        handler = lambda *args, **kwargs: FrontendHandler(*args, directory=directory, **kwargs)
        with ReusableTCPServer(("", port), handler) as httpd:
            print(f"[WEB] Server running on http://localhost:{port} (serving {directory})")
            httpd.serve_forever()
    except OSError as e:
        if getattr(e, 'winerror', None) == 10013 or getattr(e, 'winerror', None) == 10048 or e.errno == 98:
            print(f"[WEB] Port {port} in use or blocked, trying next...")
            # Try next port
            for fallback in range(port + 1, port + 10):
                try:
                    handler = lambda *args, **kwargs: FrontendHandler(*args, directory=directory, **kwargs)
                    with ReusableTCPServer(("", fallback), handler) as httpd:
                        print(f"[WEB] Server running on http://localhost:{fallback} (serving {directory})")
                        httpd.serve_forever()
                        break
                except OSError:
                    continue
        else:
            raise


def main():
    """Main function"""
    print("=" * 60)
    print("Spinning Mill Quality Monitoring Platform")
    print("Local Development Mode")
    print("=" * 60)
    print()
    
    # Create simulation engine
    simulation = SimulationEngine()
    
    # Create API server
    api_server = APIServer(simulation)
    
    # Start API server in background thread
    api_thread = threading.Thread(target=api_server.start, daemon=True)
    api_thread.start()
    
    # Give API server time to start
    time.sleep(1)
    
    # Start frontend servers in background threads
    print(f"[WEB] Starting operator app...")
    operator_thread = threading.Thread(
        target=start_frontend_server,
        args=(PORT, "frontend/operator-app"),
        daemon=True
    )
    operator_thread.start()
    
    print(f"[WEB] Starting supervisor dashboard...")
    supervisor_thread = threading.Thread(
        target=start_frontend_server,
        args=(3001, "frontend/supervisor-dashboard"),
        daemon=True
    )
    supervisor_thread.start()
    
    # Give servers time to start
    time.sleep(2)
    
    print()
    print("=" * 60)
    print("SYSTEM READY")
    print("=" * 60)
    print()
    print("Access URLs:")
    print(f"  Operator App:       http://localhost:{PORT}")
    print(f"  Supervisor Dashboard: http://localhost:3001")
    print(f"  API Server:         http://localhost:{API_PORT}")
    print()
    print("Press Ctrl+C to stop")
    print("=" * 60)
    print()
    
    # Start simulation in main thread
    try:
        simulation.run()
    except KeyboardInterrupt:
        print("\n\n[SIMULATION] Stopping...")
        simulation.running = False
        print("[SIMULATION] Stopped.")
        sys.exit(0)

if __name__ == "__main__":
    main()