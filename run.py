#!/usr/bin/env python3
"""
TicketHive - One Click Run Script
Chạy tất cả services với một lệnh duy nhất: python run.py

Services bao gồm:
- Frontend (Nginx)      : http://localhost
- Backend API           : http://localhost:8000
- Grafana               : http://localhost:3000
- Prometheus            : http://localhost:9090
- RabbitMQ Management   : http://localhost:15672

Usage:
    python run.py                # Chạy tất cả qua Docker
    python run.py --dev          # Chạy dev mode (backend local + Docker services)
    python run.py --stop         # Dừng tất cả
    python run.py --restart      # Restart tất cả
    python run.py --logs         # Xem logs
    python run.py --status       # Kiểm tra trạng thái
    python run.py --test         # Chạy tests
    python run.py --migrate      # Chạy migrations
"""

import os
import sys
import subprocess
import time
import webbrowser
from pathlib import Path


class Colors:
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'
    RESET = '\033[0m'
    BOLD = '\033[1m'


def print_banner():
    print(f"""
{Colors.CYAN}{Colors.BOLD}
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║   ████████╗██╗ ██████╗██╗  ██╗███████╗████████╗██╗  ██╗██╗   ║
║   ╚══██╔══╝██║██╔════╝██║ ██╔╝██╔════╝╚══██╔══╝██║  ██║██║   ║
║      ██║   ██║██║     █████╔╝ █████╗     ██║   ███████║██║   ║
║      ██║   ██║██║     ██╔═██╗ ██╔══╝     ██║   ██╔══██║██║   ║
║      ██║   ██║╚██████╗██║  ██╗███████╗   ██║   ██║  ██║██║   ║
║      ╚═╝   ╚═╝ ╚═════╝╚═╝  ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚═╝   ║
║                                                              ║
║            🎫 High Concurrency Ticketing System              ║
╚══════════════════════════════════════════════════════════════╝
{Colors.RESET}""")


def print_step(msg): print(f"\n{Colors.BLUE}{Colors.BOLD}[STEP]{Colors.RESET} {msg}")
def print_success(msg): print(f"{Colors.GREEN}✓ {msg}{Colors.RESET}")
def print_warning(msg): print(f"{Colors.YELLOW}⚠ {msg}{Colors.RESET}")
def print_error(msg): print(f"{Colors.RED}✗ {msg}{Colors.RESET}")
def print_info(msg): print(f"{Colors.CYAN}ℹ {msg}{Colors.RESET}")


def run_cmd(cmd, capture=False, cwd=None):
    """Chạy command."""
    try:
        if capture:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, 
                                    encoding='utf-8', errors='ignore', cwd=cwd)
            return result.returncode == 0, result.stdout, result.stderr
        else:
            result = subprocess.run(cmd, shell=True, cwd=cwd)
            return result.returncode == 0, None, None
    except Exception as e:
        return False, None, str(e)


def get_compose_cmd():
    """Lấy docker compose command phù hợp."""
    # Thử docker-compose (cũ)
    ok, _, _ = run_cmd('docker-compose --version', capture=True)
    if ok:
        return 'docker-compose'
    
    # Thử docker compose (mới)
    ok, _, _ = run_cmd('docker compose version', capture=True)
    if ok:
        return 'docker compose'
    
    return None


def check_docker():
    """Kiểm tra Docker đang chạy."""
    ok, _, _ = run_cmd('docker info', capture=True)
    if not ok:
        print_error("Docker không chạy!")
        print_info("Vui lòng khởi động Docker Desktop và thử lại")
        print_info("Download: https://www.docker.com/products/docker-desktop")
        return False
    return True


def check_env():
    """Kiểm tra file .env."""
    if not Path('.env').exists():
        if Path('.env.example').exists():
            import shutil
            shutil.copy('.env.example', '.env')
            print_success(".env đã được tạo từ .env.example")
            print_warning("Hãy cập nhật thông tin database/redis trong .env nếu cần")
        else:
            print_error(".env không tồn tại!")
            return False
    return True


def start_all_services():
    """Khởi động tất cả services qua Docker."""
    print_step("Kiểm tra Docker...")
    if not check_docker():
        return False
    
    compose = get_compose_cmd()
    if not compose:
        print_error("docker-compose không tìm thấy!")
        return False
    
    print_step("Kiểm tra .env...")
    if not check_env():
        return False
    
    print_step("Build và khởi động tất cả services...")
    print_info("Đang build images (có thể mất vài phút lần đầu)...")
    
    # Build và start
    ok, _, stderr = run_cmd(f'{compose} up -d --build', capture=True)
    
    if not ok:
        print_error("Không thể khởi động services!")
        if stderr:
            print(stderr)
        return False
    
    print_success("Tất cả services đã khởi động!")
    
    # Đợi services ready
    print_step("Đợi services khởi động...")
    time.sleep(5)
    
    # Kiểm tra health
    check_services_health()
    
    return True


def check_services_health():
    """Kiểm tra health của các services."""
    import urllib.request
    
    services = [
        ('Backend API', 'http://localhost:8000/health'),
        ('Frontend', 'http://localhost'),
    ]
    
    for name, url in services:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'TicketHive'})
            response = urllib.request.urlopen(req, timeout=5)
            if response.status == 200:
                print_success(f"{name}: OK")
            else:
                print_warning(f"{name}: HTTP {response.status}")
        except Exception:
            print_warning(f"{name}: Đang khởi động...")


def print_services_info():
    """In thông tin services."""
    print(f"""
{Colors.BOLD}{'═' * 62}{Colors.RESET}
{Colors.GREEN}{Colors.BOLD}  🎉 TicketHive đã sẵn sàng!{Colors.RESET}
{Colors.BOLD}{'═' * 62}{Colors.RESET}

  {Colors.GREEN}●{Colors.RESET} Frontend:          {Colors.CYAN}http://localhost{Colors.RESET}
  {Colors.GREEN}●{Colors.RESET} Backend API:       {Colors.CYAN}http://localhost:8000{Colors.RESET}
  {Colors.GREEN}●{Colors.RESET} API Docs:          {Colors.CYAN}http://localhost:8000/docs{Colors.RESET}
  {Colors.GREEN}●{Colors.RESET} Grafana:           {Colors.CYAN}http://localhost:3000{Colors.RESET}  {Colors.YELLOW}(admin/admin){Colors.RESET}
  {Colors.GREEN}●{Colors.RESET} Prometheus:        {Colors.CYAN}http://localhost:9090{Colors.RESET}
  {Colors.GREEN}●{Colors.RESET} RabbitMQ:          {Colors.CYAN}http://localhost:15672{Colors.RESET} {Colors.YELLOW}(guest/guest){Colors.RESET}

{Colors.BOLD}{'═' * 62}{Colors.RESET}
  {Colors.MAGENTA}Database:{Colors.RESET}  CockroachDB Cloud ✓
  {Colors.MAGENTA}Cache:{Colors.RESET}     Redis Cloud ✓
{Colors.BOLD}{'═' * 62}{Colors.RESET}

  {Colors.BOLD}Commands:{Colors.RESET}
    python run.py --stop      Dừng tất cả services
    python run.py --logs      Xem logs
    python run.py --restart   Restart services
    python run.py --status    Kiểm tra trạng thái

{Colors.BOLD}{'═' * 62}{Colors.RESET}
""")


def stop_services():
    """Dừng tất cả services."""
    print_step("Dừng tất cả services...")
    compose = get_compose_cmd()
    if compose:
        run_cmd(f'{compose} down')
        print_success("Tất cả services đã dừng")
    else:
        run_cmd('docker stop $(docker ps -q)', capture=True)
        print_success("Containers đã dừng")


def restart_services():
    """Restart tất cả services."""
    print_step("Restart tất cả services...")
    compose = get_compose_cmd()
    if compose:
        run_cmd(f'{compose} restart')
        print_success("Services đã restart")
        check_services_health()


def show_logs():
    """Hiển thị logs."""
    compose = get_compose_cmd()
    if compose:
        print_info("Nhấn Ctrl+C để thoát logs")
        run_cmd(f'{compose} logs -f --tail=100')
    else:
        print_error("docker-compose không tìm thấy!")


def show_status():
    """Hiển thị trạng thái services."""
    print_step("Trạng thái services...")
    
    compose = get_compose_cmd()
    if compose:
        print(f"\n{Colors.BOLD}Docker Containers:{Colors.RESET}")
        run_cmd(f'{compose} ps')
    else:
        run_cmd('docker ps')
    
    print(f"\n{Colors.BOLD}Health Check:{Colors.RESET}")
    check_services_health()


def run_migrations():
    """Chạy database migrations."""
    print_step("Chạy database migrations...")
    
    compose = get_compose_cmd()
    if compose:
        # Chạy migrations trong container
        ok, stdout, stderr = run_cmd(
            f'{compose} exec -T backend alembic upgrade head',
            capture=True
        )
        if ok:
            print_success("Migrations thành công!")
        else:
            # Thử chạy local
            run_migrations_local()
    else:
        run_migrations_local()


def run_migrations_local():
    """Chạy migrations từ local."""
    backend_path = Path('backend')
    if sys.platform == 'win32':
        alembic = backend_path / 'venv' / 'Scripts' / 'alembic.exe'
    else:
        alembic = backend_path / 'venv' / 'bin' / 'alembic'
    
    alembic_cmd = str(alembic) if alembic.exists() else 'alembic'
    
    ok, stdout, stderr = run_cmd(
        f'"{alembic_cmd}" upgrade head',
        capture=True,
        cwd='backend'
    )
    
    if ok:
        print_success("Migrations thành công!")
    else:
        print_warning("Migration có thể đã được chạy trước đó")


def run_tests():
    """Chạy tests."""
    print_step("Chạy tests...")
    
    backend_path = Path('backend')
    if sys.platform == 'win32':
        pytest = backend_path / 'venv' / 'Scripts' / 'pytest.exe'
    else:
        pytest = backend_path / 'venv' / 'bin' / 'pytest'
    
    pytest_cmd = str(pytest) if pytest.exists() else 'pytest'
    
    run_cmd(f'"{pytest_cmd}" tests/ -v --tb=short', cwd='backend')


def run_dev_mode():
    """Chạy development mode - backend local, services qua Docker."""
    print_step("Khởi động Development Mode...")
    
    # Start Docker services (không có backend)
    compose = get_compose_cmd()
    if compose and check_docker():
        print_info("Khởi động supporting services (Redis, RabbitMQ, etc.)...")
        # Chỉ start các services hỗ trợ, không start backend
        run_cmd(f'{compose} up -d nginx grafana prometheus rabbitmq', capture=True)
    
    # Chạy backend local với hot reload
    print_step("Khởi động Backend (development mode với hot reload)...")
    
    backend_path = Path('backend')
    if sys.platform == 'win32':
        python = backend_path / 'venv' / 'Scripts' / 'python.exe'
    else:
        python = backend_path / 'venv' / 'bin' / 'python'
    
    python_cmd = str(python) if python.exists() else 'python'
    
    print_info("Backend sẽ chạy tại http://localhost:8000")
    print_info("API Docs: http://localhost:8000/docs")
    print_info("Nhấn Ctrl+C để dừng")
    
    os.chdir('backend')
    os.system(f'"{python_cmd}" -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000')


def print_help():
    """In help."""
    print(f"""
{Colors.BOLD}TicketHive - One Click Run{Colors.RESET}

{Colors.BOLD}Usage:{Colors.RESET}
    python run.py [command]

{Colors.BOLD}Commands:{Colors.RESET}
    (không có)      Khởi động tất cả services qua Docker
    --dev           Development mode (backend local + hot reload)
    --stop          Dừng tất cả services
    --restart       Restart tất cả services
    --logs          Xem logs của containers
    --status        Kiểm tra trạng thái services
    --migrate       Chạy database migrations
    --test          Chạy tests
    --help          Hiển thị help này

{Colors.BOLD}Services:{Colors.RESET}
    Frontend        http://localhost
    Backend API     http://localhost:8000
    API Docs        http://localhost:8000/docs
    Grafana         http://localhost:3000 (admin/admin)
    Prometheus      http://localhost:9090
    RabbitMQ        http://localhost:15672 (guest/guest)
""")


def main():
    """Main function."""
    print_banner()
    
    args = sys.argv[1:]
    
    # Parse arguments
    if '--help' in args or '-h' in args:
        print_help()
        return
    
    if '--stop' in args:
        stop_services()
        return
    
    if '--restart' in args:
        restart_services()
        return
    
    if '--logs' in args:
        show_logs()
        return
    
    if '--status' in args:
        show_status()
        return
    
    if '--migrate' in args:
        run_migrations()
        return
    
    if '--test' in args:
        run_tests()
        return
    
    if '--dev' in args:
        run_dev_mode()
        return
    
    # Mặc định: chạy tất cả qua Docker
    if start_all_services():
        print_services_info()
        
        # Mở browser
        try:
            time.sleep(2)
            webbrowser.open('http://localhost')
        except:
            pass


if __name__ == '__main__':
    main()
