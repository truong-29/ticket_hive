#!/usr/bin/env python3
"""
TicketHive - Setup Script
Cài đặt tất cả dependencies và cấu hình môi trường.

Usage:
    python setup.py              # Cài đặt đầy đủ
    python setup.py --dev        # Cài đặt cho development
    python setup.py --docker     # Chỉ setup Docker
    python setup.py --env        # Chỉ tạo file .env
"""

import os
import sys
import shutil
import subprocess
import secrets
from pathlib import Path


class Colors:
    """ANSI color codes for terminal output."""
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    RESET = '\033[0m'
    BOLD = '\033[1m'


def print_step(message: str):
    """Print a step message."""
    print(f"\n{Colors.BLUE}{Colors.BOLD}[STEP]{Colors.RESET} {message}")


def print_success(message: str):
    """Print a success message."""
    print(f"{Colors.GREEN}✓ {message}{Colors.RESET}")


def print_warning(message: str):
    """Print a warning message."""
    print(f"{Colors.YELLOW}⚠ {message}{Colors.RESET}")


def print_error(message: str):
    """Print an error message."""
    print(f"{Colors.RED}✗ {message}{Colors.RESET}")


def print_info(message: str):
    """Print an info message."""
    print(f"{Colors.BLUE}ℹ {message}{Colors.RESET}")


def run_command(command: str, cwd: str = None, check: bool = True) -> bool:
    """Run a shell command."""
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore'  # Ignore encoding errors on Windows
        )
        if result.returncode != 0 and check:
            print_error(f"Command failed: {command}")
            if result.stderr:
                print(result.stderr)
            return False
        return True
    except Exception as e:
        print_error(f"Error running command: {e}")
        return False


def check_prerequisites() -> bool:
    """Check if required tools are installed."""
    print_step("Kiểm tra prerequisites...")
    
    required_tools = {
        'python': 'python --version',
        'pip': 'pip --version',
        'docker': 'docker --version',
        'docker-compose': 'docker-compose --version'
    }
    
    all_ok = True
    for tool, command in required_tools.items():
        result = subprocess.run(command, shell=True, capture_output=True)
        if result.returncode == 0:
            print_success(f"{tool} đã được cài đặt")
        else:
            print_warning(f"{tool} chưa được cài đặt")
            if tool in ['python', 'pip']:
                all_ok = False
    
    return all_ok


def create_env_file():
    """Create .env file from .env.example."""
    print_step("Tạo file .env...")
    
    env_example = Path('.env.example')
    env_file = Path('.env')
    
    if env_file.exists():
        print_warning(".env đã tồn tại, bỏ qua...")
        return
    
    if not env_example.exists():
        print_error(".env.example không tồn tại!")
        return
    
    # Read example and generate secure values
    content = env_example.read_text()
    
    # Generate secure JWT secret
    jwt_secret = secrets.token_hex(32)
    content = content.replace(
        'JWT_SECRET_KEY=your-super-secret-key-change-in-production',
        f'JWT_SECRET_KEY={jwt_secret}'
    )
    
    # Set DEBUG to true for development
    content = content.replace('DEBUG=false', 'DEBUG=true')
    
    env_file.write_text(content)
    print_success(".env đã được tạo với JWT_SECRET_KEY ngẫu nhiên")


def install_python_dependencies():
    """Install Python dependencies."""
    print_step("Cài đặt Python dependencies...")
    
    backend_path = Path('backend').resolve()
    requirements_file = backend_path / 'requirements.txt'
    
    if not requirements_file.exists():
        print_error("backend/requirements.txt không tồn tại!")
        return False
    
    # Create virtual environment if not exists
    venv_path = backend_path / 'venv'
    if not venv_path.exists():
        print("Tạo virtual environment...")
        if not run_command(f'python -m venv "{venv_path}"'):
            return False
        print_success("Virtual environment đã được tạo")
    
    # Determine pip path based on OS
    if sys.platform == 'win32':
        pip_path = venv_path / 'Scripts' / 'pip.exe'
    else:
        pip_path = venv_path / 'bin' / 'pip'
    
    # Wait a moment for venv to be ready
    import time
    time.sleep(1)
    
    if not pip_path.exists():
        print_error(f"pip không tìm thấy tại: {pip_path}")
        print_info("Thử cài đặt trực tiếp với pip hệ thống...")
        if run_command(f'pip install -r "{requirements_file}"'):
            print_success("Dependencies đã được cài đặt (system pip)")
            return True
        return False
    
    # Install dependencies
    print("Cài đặt dependencies từ requirements.txt...")
    if run_command(f'"{pip_path}" install -r "{requirements_file}"'):
        print_success("Dependencies đã được cài đặt")
        return True
    
    # Fallback: try with system pip
    print_warning("Thử lại với pip hệ thống...")
    if run_command(f'pip install -r "{requirements_file}"'):
        print_success("Dependencies đã được cài đặt (system pip)")
        return True
    
    return False


def setup_docker():
    """Setup Docker containers."""
    print_step("Setup Docker containers...")
    
    # Check if docker-compose.yml exists
    if not Path('docker-compose.yml').exists():
        print_error("docker-compose.yml không tồn tại!")
        return False
    
    # Check if Docker is available
    docker_available = run_command('docker --version', check=False)
    if not docker_available:
        print_warning("Docker chưa được cài đặt hoặc không chạy")
        print_info("Bạn có thể cài Docker Desktop từ: https://www.docker.com/products/docker-desktop")
        print_info("Bỏ qua bước Docker setup...")
        return True  # Don't fail, just skip
    
    # Try docker-compose or docker compose
    compose_cmd = None
    if run_command('docker-compose --version', check=False):
        compose_cmd = 'docker-compose'
    elif run_command('docker compose version', check=False):
        compose_cmd = 'docker compose'
    
    if not compose_cmd:
        print_warning("docker-compose chưa được cài đặt")
        print_info("Với Docker Desktop mới, sử dụng 'docker compose' (không có dấu gạch ngang)")
        print_info("Bỏ qua bước Docker setup...")
        return True
    
    # Build images
    print(f"Building Docker images với {compose_cmd}...")
    if not run_command(f'{compose_cmd} build', check=False):
        print_warning("Không thể build Docker images (có thể Docker chưa chạy)")
        return True
    print_success("Docker images đã được build")
    
    return True


def setup_database():
    """Setup database migrations."""
    print_step("Setup database (chạy migrations)...")
    
    backend_path = Path('backend').resolve()
    venv_path = backend_path / 'venv'
    
    # Determine alembic path based on OS
    if sys.platform == 'win32':
        alembic_path = venv_path / 'Scripts' / 'alembic.exe'
    else:
        alembic_path = venv_path / 'bin' / 'alembic'
    
    # Check if alembic exists in venv
    if alembic_path.exists():
        alembic_cmd = f'"{alembic_path}"'
    else:
        # Try system alembic
        alembic_cmd = 'alembic'
    
    print_info("Đang chạy database migrations...")
    print_info("Kết nối đến CockroachDB Cloud...")
    
    # Run migrations
    result = subprocess.run(
        f'{alembic_cmd} upgrade head',
        shell=True,
        cwd=str(backend_path),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='ignore'
    )
    
    if result.returncode == 0:
        print_success("Database migrations đã chạy thành công!")
        if result.stdout:
            print(result.stdout)
        return True
    else:
        print_warning("Không thể chạy migrations tự động")
        if result.stderr:
            print_error(result.stderr)
        print_info("Bạn có thể chạy thủ công sau:")
        print_info("  cd backend")
        print_info("  alembic upgrade head")
        print_info("Hoặc: python run.py --migrate")
        return True  # Don't fail setup


def print_next_steps():
    """Print next steps for the user."""
    print(f"\n{Colors.GREEN}{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"{Colors.GREEN}{Colors.BOLD}Setup hoàn tất!{Colors.RESET}")
    print(f"{Colors.GREEN}{Colors.BOLD}{'='*60}{Colors.RESET}")
    
    print(f"\n{Colors.BOLD}Các bước tiếp theo:{Colors.RESET}")
    print("""
1. Khởi động tất cả services:
   python run.py

2. Hoặc khởi động từng phần:
   python run.py --docker    # Chỉ Docker services
   python run.py --backend   # Chỉ Backend
   python run.py --test      # Chạy tests

3. Truy cập:
   - Frontend: http://localhost
   - API Docs: http://localhost:8000/docs
   - Grafana:  http://localhost:3000 (admin/admin)
   - RabbitMQ: http://localhost:15672 (guest/guest)
""")


def main():
    """Main setup function."""
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"{Colors.BOLD}   TicketHive - Setup Script{Colors.RESET}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}")
    
    args = sys.argv[1:]
    
    # Parse arguments
    do_all = len(args) == 0
    do_dev = '--dev' in args
    do_docker = '--docker' in args
    do_env = '--env' in args
    
    # Check prerequisites
    if not check_prerequisites():
        print_error("Vui lòng cài đặt các tools cần thiết trước!")
        sys.exit(1)
    
    # Create .env file
    if do_all or do_env or do_dev:
        create_env_file()
    
    # Install Python dependencies
    if do_all or do_dev:
        install_python_dependencies()
    
    # Setup Docker
    if do_all or do_docker:
        setup_docker()
    
    # Setup database info
    if do_all or do_dev:
        setup_database()
    
    # Print next steps
    print_next_steps()


if __name__ == '__main__':
    main()
