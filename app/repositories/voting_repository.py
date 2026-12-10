from sqlalchemy import func, select

from app.extensions import db
from app.models import Event, EventCategory, EventVote, TripMember


def get_event(event_id):
    return db.session.get(Event, event_id)


def events_of_trip(trip_id, categories):
    return (Event.query
            .filter(Event.trip_id == trip_id, Event.category.in_(categories))
            .order_by(Event.name, Event.id)
            .all())


def categories_of_trip(trip_id):
    return EventCategory.query.filter_by(trip_id=trip_id).order_by(EventCategory.id).all()


def add_category(trip_id, name):
    category = EventCategory(trip_id=trip_id, name=name)
    db.session.add(category)
    db.session.commit()
    return category


def add_event(trip_id, name, category, description=None):
    event = Event(trip_id=trip_id, name=name, category=category, description=description)
    db.session.add(event)
    db.session.commit()
    return event


def delete_event(event):
    db.session.delete(event)
    db.session.commit()


def lock_member(member_id):
    db.session.execute(select(TripMember.id).where(TripMember.id == member_id).with_for_update())


def has_vote(member_id, event_id):
    return db.session.query(EventVote.query
                            .filter_by(trip_member_id=member_id, event_id=event_id, vote=True)
                            .exists()).scalar()


def has_vote_in_category(member_id, trip_id, category):
    return db.session.query(EventVote.query.join(Event)
                            .filter(EventVote.trip_member_id == member_id, EventVote.vote.is_(True),
                                    Event.trip_id == trip_id, Event.category == category)
                            .exists()).scalar()


def add_vote(member_id, event_id):
    vote = EventVote(trip_member_id=member_id, event_id=event_id, vote=True)
    db.session.add(vote)
    db.session.commit()
    return vote


def delete_vote(member_id, event_id):
    deleted = EventVote.query.filter_by(trip_member_id=member_id, event_id=event_id).delete()
    db.session.commit()
    return deleted


def rollback():
    db.session.rollback()


def count_votes(event_id):
    return EventVote.query.filter_by(event_id=event_id, vote=True).count()


def count_votes_by_event(trip_id):
    rows = (db.session.query(EventVote.event_id, func.count(EventVote.id))
            .join(Event)
            .filter(Event.trip_id == trip_id, EventVote.vote.is_(True))
            .group_by(EventVote.event_id)
            .all())
    return dict(rows)


def voted_event_ids(member_id):
    rows = db.session.query(EventVote.event_id).filter_by(trip_member_id=member_id, vote=True).all()
    return {event_id for (event_id,) in rows}
