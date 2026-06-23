#!/usr/bin/env python3
"""
Master Startup Script - Runs Complete Quality Monitoring Platform
Starts all components: Operator UI, Supervisor Dashboard, Flask Dashboard, API Server, Simulation
"""

import subprocess
import time
import sys
import os
from pathlib import Path

def print_banner():
    print("=" * 80)
    print(" " * 20 + "SPINNING MILL QUALITY MONITORING PLATFORM")
    print(" " * 30 + "Complete System Startup")
    print("=" * 80)
    print()

def check_python():
    """Check Python version"""
    print(f"Python version: {sys.version}")
    print()

def start_component(name, command, cwd=None, delay=2):
    """Start a system component"""
    print(f"[STARTING] {name}...")
    try:
        if cwd:
            process = subprocess.Popen(
                command,
                shell=True,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
        else:
            process = subprocess.Popen(
                command,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
        print(f"[OK] {name} started (PID: {process.pid})")
        time.sleep(delay)
        return process
    except Exception as e:
        print(f"[ERROR] Failed to start {name}: {e}")
        return None

def main():
    print_banner()
    check_python()
    
    processes = []
    
    # Get current directory
    base_dir = Path(__file__).parent.absolute()
    
    print("Starting all system components...")
    print()
    
    # 1. Flask Dashboard (Port 5000)
    print("=" * 80)
    print("1. Starting Flask Real-Time Dashboard...")
    p1 = start_component(
        "Flask Dashboard (http://localhost:5000)",
        f'python "{base_dir}/backend/dashboard/app.py"',
        delay=3
    )
    if p1:
        processes.append(("Flask Dashboard", p1))
    
    # 2. Local Development Server (Ports 3000, 3001, 8000)
    print("=" * 80)
    print("2. Starting Local Development Server...")
    print("   - Operator App: http://localhost:3000")
    print("   - Supervisor Dashboard: http://localhost:3001")
    print("   - API Server: http://localhost:8000")
    p2 = start_component(
        "Local Dev Server",
        f'python "{base_dir}/run_local.py"',
        delay=2
    )
    if p2:
        processes.append(("Local Dev Server", p2))
    
    print()
    print("=" * 80)
    print(" " * 25 + "SYSTEM STARTUP COMPLETE!")
    print("=" * 80)
    print()
    print("Access URLs:")
    print("  🌐 Flask Dashboard:     http://localhost:5000")
    print("  🎯 Operator App:        http://localhost:3000")
    print("  📊 Supervisor Dashboard: http://localhost:3001")
    print("  🔌 API Server:          http://localhost:8000")
    print()
    print("Components Running:")
    for name, _ in processes:
        print(f"  ✅ {name}")
    print()
    print("Press Ctrl+C to stop all services")
    print("=" * 80)
    print()
    
    # Keep script running
    try:
        while True:
            time.sleep(1)
            # Check if processes are still running
            for name, proc in processes:
                if proc.poll() is not None:
                    print(f"[WARNING] {name} has stopped")
    except KeyboardInterrupt:
        print()
        print("=" * 80)
        print("Shutting down all services...")
        for name, proc in processes:
            try:
                proc.terminate()
                print(f"[STOPPED] {name}")
            except:
                pass
        print("All services stopped.")
        print("=" * 80)

if __name__ == "__main__":
    main()