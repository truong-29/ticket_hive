"""Create orders and order_items tables

Revision ID: 003_create_orders
Revises: 002_create_events_tickets
Create Date: 2024-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '003_create_orders'
down_revision: Union[str, None] = '002_create_events_tickets'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create orders and order_items tables with all required fields and indexes."""
    
    # Create order status enum
    orderstatus_enum = postgresql.ENUM('PENDING', 'PAID', 'CANCELLED', name='orderstatus', create_type=False)
    orderstatus_enum.create(op.get_bind(), checkfirst=True)
    
    # Create orders table
    op.create_table(
        'orders',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('total_amount', sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column('status', sa.Enum('PENDING', 'PAID', 'CANCELLED', name='orderstatus'), nullable=False, server_default='PENDING'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes on orders table
    op.create_index(op.f('ix_orders_user_id'), 'orders', ['user_id'], unique=False)
    op.create_index(op.f('ix_orders_status'), 'orders', ['status'], unique=False)
    
    # Create order_items table
    op.create_table(
        'order_items',
        sa.Column('id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('order_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('ticket_id', postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['ticket_id'], ['tickets.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ticket_id', name='uq_order_items_ticket_id')  # Each ticket can only be in one order
    )
    
    # Create indexes on order_items table
    op.create_index(op.f('ix_order_items_order_id'), 'order_items', ['order_id'], unique=False)
    op.create_index(op.f('ix_order_items_ticket_id'), 'order_items', ['ticket_id'], unique=False)
    # Composite index for efficient queries
    op.create_index('ix_order_items_order_id_ticket_id', 'order_items', ['order_id', 'ticket_id'], unique=False)


def downgrade() -> None:
    """Drop orders and order_items tables."""
    # Drop order_items table and indexes
    op.drop_index('ix_order_items_order_id_ticket_id', table_name='order_items')
    op.drop_index(op.f('ix_order_items_ticket_id'), table_name='order_items')
    op.drop_index(op.f('ix_order_items_order_id'), table_name='order_items')
    op.drop_table('order_items')
    
    # Drop orders table and indexes
    op.drop_index(op.f('ix_orders_status'), table_name='orders')
    op.drop_index(op.f('ix_orders_user_id'), table_name='orders')
    op.drop_table('orders')
    
    # Drop the order status enum type
    op.execute('DROP TYPE IF EXISTS orderstatus')
