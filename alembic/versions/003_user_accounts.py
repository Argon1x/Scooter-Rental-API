from alembic import op
import sqlalchemy as sa


revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as table:
        table.add_column(sa.Column("login", sa.String(32), nullable=True))
        table.add_column(sa.Column("password_hash", sa.String(255), nullable=True))
        table.add_column(sa.Column("role", sa.String(10), nullable=False, server_default="user"))
        table.create_unique_constraint("uq_users_login", ["login"])
        table.create_check_constraint("ck_users_role", "role IN ('user', 'admin')")
        table.create_check_constraint(
            "ck_users_credentials",
            "(login IS NULL AND password_hash IS NULL AND role = 'user') OR "
            "(login IS NOT NULL AND password_hash IS NOT NULL)",
        )
    op.create_index("ix_rentals_user_id", "rentals", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_rentals_user_id", table_name="rentals")
    with op.batch_alter_table("users") as table:
        table.drop_constraint("ck_users_credentials", type_="check")
        table.drop_constraint("ck_users_role", type_="check")
        table.drop_constraint("uq_users_login", type_="unique")
        table.drop_column("role")
        table.drop_column("password_hash")
        table.drop_column("login")
