"""
Real-Time Dashboard Backend
Flask + SocketIO for live industrial monitoring
"""

from flask import Flask, render_template, jsonify
from flask_socketio import SocketIO, emit
from datetime import datetime
import random
import time
import threading
import logging

# Setup
app = Flask(__name__)
app.config['SECRET_KEY'] = 'quality-platform-secret-2026'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

logger = logging.getLogger(__name__)

# ============================================
# Simulation Data (Replace with real backend)
# ============================================

class SimulationEngine:
    """Simulates real-time calculation data"""
    
    def __init__(self):
        self.running = False
        self.nominal_weight = 38.30
        self.samples = []
        self.sample_count = 0
        self.max_samples = 10
        
    def generate_calculation(self):
        """Generate new calculation data"""
        # Simulate weight with realistic variation
        noise = random.gauss(0, 0.1)
        weight = self.nominal_weight + noise
        
        # 5% chance of outlier
        if random.random() < 0.05:
            weight += random.choice([-0.5, 0.5])
        
        weight = round(weight, 2)
        self.samples.append(weight)
        self.sample_count += 1
        
        # Calculate quality metrics
        n = len(self.samples)
        mean = sum(self.samples) / n
        variance = sum((s - mean) ** 2 for s in self.samples) / (n - 1) if n > 1 else 0
        sd = variance ** 0.5
        cv = (sd / mean) * 100 if mean > 0 else 0
        g = (mean / self.nominal_weight) * 100
        
        # Determine status
        if cv > 1.5:
            status = "FAIL"
            status_color = "#f44336"
        elif cv > 1.0:
            status = "WARNING"
            status_color = "#FF9800"
        else:
            status = "PASS"
            status_color = "#4CAF50"
        
        # Calculate error
        error = abs(mean - self.nominal_weight)
        error_pct = (error / self.nominal_weight) * 100
        
        # Efficiency (inverse of CV)
        efficiency = max(0, 100 - cv * 20)
        
        # Auto-reset if reached max
        if self.sample_count >= self.max_samples:
            self.samples = []
            self.sample_count = 0
        
        return {
            'timestamp': datetime.now().isoformat(),
            'value': weight,
            'target': self.nominal_weight,
            'mean': round(mean, 2),
            'sd': round(sd, 3),
            'cv': round(cv, 2),
            'g': round(g, 2),
            'error': round(error, 3),
            'error_pct': round(error_pct, 2),
            'status': status,
            'status_color': status_color,
            'efficiency': round(efficiency, 1),
            'sample_count': self.sample_count,
            'max_samples': self.max_samples,
            'n': n
        }
    
    def get_history(self, last_n=20):
        """Get recent history for chart"""
        return self.samples[-last_n:] if self.samples else []


# Global simulation engine
sim = SimulationEngine()

# ============================================
# Routes
# ============================================

@app.route('/')
def index():
    """Serve dashboard"""
    return render_template('index.html')

@app.route('/data')
def get_data():
    """REST endpoint for current data"""
    data = sim.generate_calculation()
    return jsonify(data)

@app.route('/health')
def health():
    """Health check"""
    return jsonify({'status': 'healthy', 'service': 'dashboard'})

# ============================================
# WebSocket Events
# ============================================

@socketio.on('connect')
def handle_connect():
    """Client connected"""
    logger.info('Client connected')
    emit('connected', {'message': 'Connected to dashboard'})
    
    # Send initial data
    data = sim.generate_calculation()
    emit('calculation_update', data)

@socketio.on('disconnect')
def handle_disconnect():
    """Client disconnected"""
    logger.info('Client disconnected')

@socketio.on('request_update')
def handle_update_request():
    """Send latest calculation"""
    data = sim.generate_calculation()
    emit('calculation_update', data)

# ============================================
# Background Simulation
# ============================================

def background_simulation():
    """Generate data every 2 seconds and broadcast"""
    while True:
        time.sleep(2)
        data = sim.generate_calculation()
        socketio.emit('calculation_update', data)
        socketio.emit('log_update', {
            'timestamp': data['timestamp'],
            'message': f"Sample #{data['sample_count']:2d} | "
                      f"Weight: {data['value']:6.2f}g | "
                      f"G%: {data['g']:6.2f}% | "
                      f"CV%: {data['cv']:5.2f}% | "
                      f"{'✓ PASS' if data['status'] == 'PASS' else '✗ FAIL' if data['status'] == 'FAIL' else '⚠ WARNING'}"
        })

# ============================================
# Main
# ============================================

if __name__ == '__main__':
    # Start background simulation
    sim_thread = threading.Thread(target=background_simulation, daemon=True)
    sim_thread.start()
    
    logger.info("Starting Dashboard Server...")
    logger.info("Open http://localhost:5000")
    
    # Run with SocketIO
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)