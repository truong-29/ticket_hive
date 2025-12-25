#!/usr/bin/env python3
"""
TicketHive - Seed Data Script
Tạo dữ liệu mẫu cho testing và demo.
"""

import sys
from datetime import datetime, timedelta
from decimal import Decimal
import uuid

sys.path.insert(0, '.')

from sqlalchemy import text
from app.core.config import settings
from app.db.session import init_db
from app.core.security import hash_password


def main():
    print("\n" + "=" * 60)
    print("   🎫 TicketHive - Seed Data")
    print("=" * 60)
    
    print("\n[1/3] Khởi tạo database connection...")
    try:
        init_db()
        from app.db.session import SessionLocal
        db = SessionLocal()
        print("  ✓ Kết nối database thành công")
    except Exception as e:
        print(f"  ✗ Lỗi: {e}")
        return
    
    now = datetime.utcnow()
    
    # Users data (role phải là ADMIN hoặc USER - uppercase)
    users = [
        ("admin@tickethive.com", "Admin@123", "ADMIN"),
        ("user@tickethive.com", "User@123", "USER"),
        ("demo@tickethive.com", "Demo@123", "USER"),
    ]
    
    # Events data
    events = [
        ("🎸 Rock Festival 2025", "Đại nhạc hội Rock lớn nhất năm", 500, 350000, 30),
        ("🎭 Vở kịch: Lôi Vũ", "Tác phẩm kinh điển của Tào Ngu", 200, 250000, 14),
        ("🎤 Stand-up Comedy Night", "Đêm hài độc thoại với các comedian nổi tiếng", 150, 180000, 7),
        ("🎹 Piano Recital: Chopin & Liszt", "Đêm nhạc cổ điển", 100, 500000, 21),
        ("🎬 Premiere: Phim Việt Mới", "Buổi công chiếu đặc biệt", 300, 200000, 10),
        ("🏃 Marathon Charity Run", "Giải chạy marathon từ thiện", 1000, 150000, 45),
        ("🎨 Triển lãm nghệ thuật", "Triển lãm nghệ thuật đương đại", 50, 100000, 5),
        ("🎧 EDM Festival", "Lễ hội âm nhạc điện tử", 800, 450000, 60),
    ]
    
    try:
        # Create users using raw SQL
        print("\n[2/3] Tạo Users...")
        for email, password, role in users:
            # Check exists
            result = db.execute(text("SELECT id FROM users WHERE email = :email"), {"email": email})
            if result.fetchone():
                print(f"  ⏭ User {email} đã tồn tại")
                continue
            
            user_id = str(uuid.uuid4())
            pwd_hash = hash_password(password)
            
            db.execute(text("""
                INSERT INTO users (id, email, password_hash, role, is_active, created_at)
                VALUES (:id, :email, :password_hash, :role, true, now())
            """), {
                "id": user_id,
                "email": email,
                "password_hash": pwd_hash,
                "role": role,
            })
            print(f"  ✓ Tạo user: {email} ({role})")
        
        db.commit()
        
        # Create events using raw SQL
        print("\n[3/3] Tạo Events và Tickets...")
        for title, desc, total_tickets, price, days_ahead in events:
            # Check exists
            result = db.execute(text("SELECT id FROM events WHERE title = :title"), {"title": title})
            if result.fetchone():
                print(f"  ⏭ Event '{title[:30]}...' đã tồn tại")
                continue
            
            event_id = str(uuid.uuid4())
            start_time = now + timedelta(days=days_ahead)
            
            db.execute(text("""
                INSERT INTO events (id, title, description, total_tickets, available_tickets, price, start_time, version, created_at)
                VALUES (:id, :title, :description, :total_tickets, :available_tickets, :price, :start_time, 1, now())
            """), {
                "id": event_id,
                "title": title,
                "description": desc,
                "total_tickets": total_tickets,
                "available_tickets": total_tickets,
                "price": price,
                "start_time": start_time,
            })
            
            # Create tickets
            for i in range(1, total_tickets + 1):
                ticket_id = str(uuid.uuid4())
                db.execute(text("""
                    INSERT INTO tickets (id, event_id, seat_number, status, created_at)
                    VALUES (:id, :event_id, :seat_number, 'AVAILABLE', now())
                """), {
                    "id": ticket_id,
                    "event_id": event_id,
                    "seat_number": f"SEAT-{i:04d}",
                })
            
            print(f"  ✓ Tạo event: {title[:35]}... ({total_tickets} vé)")
            db.commit()
        
        print("\n" + "=" * 60)
        print("   ✅ Seed data hoàn tất!")
        print("=" * 60)
        print("\n📋 Thông tin đăng nhập:")
        print("   Admin:  admin@tickethive.com / Admin@123")
        print("   User:   user@tickethive.com / User@123")
        print("   Demo:   demo@tickethive.com / Demo@123")
        print()
        
    except Exception as e:
        print(f"\n  ✗ Lỗi: {e}")
        db.rollback()
        import traceback
        traceback.print_exc()
    finally:
        db.close()


if __name__ == "__main__":
    main()
