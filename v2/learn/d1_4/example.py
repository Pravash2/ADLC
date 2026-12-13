"""Run from v2/:  uv run python learn/d1_4/example.py   (an in-memory SQLite, nothing to set up)"""

from sqlalchemy import Column, Integer, String, UniqueConstraint, create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base

Base = declarative_base()


class Tag(Base):  # type: ignore[misc, valid-type]
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("org", "name"),)
    id, org, name = Column(Integer, primary_key=True), Column(String), Column(String)


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
with Session(engine) as s:
    s.add_all([Tag(org="a", name="bug"), Tag(org="b", name="bug")])
    s.flush()  # sends the SQL now, but does not commit
    print("org a sees:", s.scalars(select(Tag).where(Tag.org == "a")).all())  # always filter
    try:
        with s.begin_nested():  # a savepoint: only this block rolls back on error
            s.add(Tag(org="a", name="bug"))
            s.flush()
    except IntegrityError:
        print("duplicate refused, session still usable:", s.scalars(select(Tag)).all())
