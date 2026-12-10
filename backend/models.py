"""SQLAlchemy mappings for the existing SQLite certificate register."""
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[str] = mapped_column(primary_key=True)
    zone: Mapped[str]


class Admin(Base):
    __tablename__ = "admins"
    __table_args__ = (UniqueConstraint("tenant", "email"),)
    email: Mapped[str] = mapped_column(primary_key=True)
    tenant: Mapped[str] = mapped_column(ForeignKey("tenants.id"))


class Course(Base):
    __tablename__ = "courses"
    tenant: Mapped[str] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]


class Learner(Base):
    __tablename__ = "learners"
    tenant: Mapped[str] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        ForeignKeyConstraint(["tenant", "course"], ["courses.tenant", "courses.id"]),
        ForeignKeyConstraint(["tenant", "learner"], ["learners.tenant", "learners.id"]),
    )
    tenant: Mapped[str] = mapped_column(primary_key=True)
    course: Mapped[str] = mapped_column(primary_key=True)
    learner: Mapped[str] = mapped_column(primary_key=True)
    completed: Mapped[int]


class Certificate(Base):
    __tablename__ = "certificates"
    __table_args__ = (
        ForeignKeyConstraint(["tenant", "course", "learner"],
                             ["enrollments.tenant", "enrollments.course", "enrollments.learner"]),
        UniqueConstraint("tenant", "course", "learner"),
        CheckConstraint("status IN ('valid','revoked')"),
        Index("issue_order", "tenant", "issue_date", "serial"),
    )
    serial: Mapped[str] = mapped_column(primary_key=True)
    tenant: Mapped[str]
    course: Mapped[str]
    learner: Mapped[str]
    issued_at: Mapped[str]
    issue_date: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="valid")


class Audit(Base):
    __tablename__ = "audit"
    __table_args__ = (CheckConstraint("event IN ('issued','revoked')"),)
    serial: Mapped[str] = mapped_column(ForeignKey("certificates.serial"), primary_key=True)
    event: Mapped[str] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(ForeignKey("admins.email"))
    at: Mapped[str]


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (ForeignKeyConstraint(["tenant", "actor"], ["admins.tenant", "admins.email"]),)
    tenant: Mapped[str] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[str]
    result: Mapped[str]
