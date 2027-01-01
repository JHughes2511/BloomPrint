"""SQLAlchemy ORM models."""

from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, Date,
    ForeignKey, Boolean, JSON, UniqueConstraint,
)
from sqlalchemy.orm import relationship
from .database import Base
from .softdelete import SoftDeleteMixin


class Coach(Base):
    __tablename__ = "coaches"

    id                = Column(Integer, primary_key=True, index=True)
    name              = Column(String, nullable=False)
    email             = Column(String, unique=True, index=True, nullable=False)
    password_hash     = Column(String, nullable=False)
    weight            = Column(Integer, default=45)       # BIM authority weight
    level             = Column(String, default="hs_elite_aau")
    role              = Column(String, default="coach")   # coach / scout / trainer
    # The specific title inside a program — "Director of Player Development",
    # "Assistant Coach — Guards". Free text: role says what kind of account this
    # is, and no fixed list survives contact with how programs actually title
    # their staff.
    job_title         = Column(String, nullable=True)
    program_name      = Column(String, default="SEED Academy")
    conference        = Column(String, nullable=True)     # college conference
    competition_level = Column(String, nullable=True)     # signup competition level
    country           = Column(String, nullable=True)     # account location
    city              = Column(String, nullable=True)
    google_sub        = Column(String, nullable=True)      # Google account id (Sign-In)
    # UI + AI output language (BCP-47 primary tag, e.g. "es", "ru"). Reports,
    # Ask BloomPrint, and the app interface all follow this choice.
    preferred_language = Column(String, default="en")
    # Bumped when the password is reset, which invalidates every token issued
    # before it. Stateless JWTs carry no server-side record to revoke, so this
    # counter travelling inside the token is the only thing that can end a
    # session someone else is holding.
    session_epoch      = Column(Integer, default=0, nullable=False)
    # Set the moment deletion is asked for. The row stays: fifty foreign
    # keys point at coaches and ten at player_users, most of them NOT NULL
    # and many owned by other people, so a real DELETE would take a
    # colleague's shared report down with it. See api/account_deletion.py.
    deleted_at        = Column(DateTime, nullable=True, index=True)
    # Program system & philosophy — free-text per category. Injected into every
    # report so evaluations are framed as fit-for-this-program.
    system_profile    = Column(JSON, nullable=True)
    # Imported philosophy documents, distilled to text and kept as a standing
    # reference that is fed to the model on every generation.
    philosophy_reference = Column(String, nullable=True)
    onboarded         = Column(Boolean, default=False)  # completed the philosophy onboarding
    # Coaching-style profile the AI accumulates from the coach's drawn plays
    # (hand-drawn + AI boards) and reads on every play draw-up so a short brief is
    # positioned the way this coach draws. Learned incrementally over time.
    play_style_profile   = Column(String, nullable=True)
    play_style_synced_at = Column(DateTime, nullable=True)  # latest board updated_at folded into the profile
    last_season_reminder = Column(String, nullable=True)  # season year last nudged/acknowledged
    last_active       = Column(DateTime, nullable=True)   # last app-open / login / activity
    created_at        = Column(DateTime, default=datetime.utcnow)

    evaluations         = relationship("Evaluation", back_populates="coach")
    corrections         = relationship("Correction", back_populates="coach")
    teams               = relationship("Team", back_populates="coach")
    notifications       = relationship("PlayerNotification", back_populates="coach", cascade="all, delete-orphan")
    # back_populates, not two independent relationships over the same foreign
    # key: without it SQLAlchemy treats these as separate mappings that both
    # write coach_notifications.coach_id, so setting one side leaves the other
    # stale in the same session until a refresh.
    coach_notifications = relationship(
        "CoachNotification", foreign_keys="CoachNotification.coach_id",
        cascade="all, delete-orphan", back_populates="coach",
    )


class Team(SoftDeleteMixin, Base):
    __tablename__ = "teams"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String, nullable=False)
    # Nullable because a team outlives its owner leaving it. Deleting a team
    # you own removes it from YOUR account; the staff on it keep theirs, and
    # the team is left with no owner until one of them claims it. That claim
    # path already existed for a team whose owner's account was gone — this
    # makes "the owner deleted it" reach the same state instead of taking the
    # team away from everybody.
    coach_id          = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    # Whether this is one of the coach's OWN sides, or a team they only keep
    # records on. Both live here and are used the same way — a game is between
    # two named teams, not between "us" and "them" — but a season record has to
    # be about somebody, so the ones that are theirs are marked.
    is_mine          = Column(Boolean, default=True)
    competition_level = Column(String, default="HS Varsity")
    parent_team_id   = Column(Integer, ForeignKey("teams.id"), nullable=True)  # nested sub-team
    created_at       = Column(DateTime, default=datetime.utcnow)

    coach   = relationship("Coach", back_populates="teams")
    players = relationship("Player", back_populates="team")


class Player(SoftDeleteMixin, Base):
    __tablename__ = "players"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String, nullable=False)
    position         = Column(String)
    jersey_number    = Column(String)
    age              = Column(Integer)
    height           = Column(String)
    wingspan         = Column(String)
    weight           = Column(String)
    standing_reach   = Column(String)
    country          = Column(String)
    state            = Column(String)
    city             = Column(String)
    school_name      = Column(String)
    program_name     = Column(String, default="SEED Academy")
    competition_level = Column(String, default="HS Varsity")
    notes            = Column(Text)
    # Parent/guardian consent for minors (under 18). None = not specified.
    parent_permission = Column(Boolean, nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow)
    # Which side of a merge wins a disagreement. Two coaches keeping the same
    # player both being right is the normal case — one of them measured more
    # recently, and that is the answer the roster should carry.
    updated_at       = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    team_id          = Column(Integer, ForeignKey("teams.id"), nullable=True)
    coach_id         = Column(Integer, ForeignKey("coaches.id"), nullable=True)  # roster owner

    evaluations      = relationship("Evaluation", back_populates="player",
                                    order_by="Evaluation.created_at")
    team             = relationship("Team", back_populates="players")
    player_user      = relationship("PlayerUser", back_populates="player", uselist=False)


class Evaluation(SoftDeleteMixin, Base):
    __tablename__ = "evaluations"

    id               = Column(Integer, primary_key=True, index=True)
    player_id        = Column(Integer, ForeignKey("players.id"), nullable=False)
    coach_id         = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    output_type      = Column(String, nullable=False)
    title            = Column(String)   # optional display title (e.g. "A vs B" for match-ups)
    competition_level = Column(String)
    coach_weight     = Column(Integer)
    coach_notes      = Column(Text)
    video_path       = Column(String)
    report_text      = Column(Text)
    # What the film logged of this player (video_vision/player_events.py),
    # kept so the tendencies the report quotes can be checked and counted again.
    film_events      = Column(JSON, nullable=True)
    overall_grade    = Column(Float)
    pillar_grades    = Column(JSON)   # {"offensive_skills": 7.2, ...}
    key_questions    = Column(JSON)   # list of strings
    green_flags      = Column(JSON)
    watch_flags      = Column(JSON)
    created_at       = Column(DateTime, default=datetime.utcnow)

    player           = relationship("Player", back_populates="evaluations")
    coach            = relationship("Coach", back_populates="evaluations")
    corrections      = relationship("Correction", back_populates="evaluation")


class PlayerVideo(Base):
    """A film uploaded for a player, kept for the player-profile video catalog.
    Links back to the report/eval/training it helped create so a coach can
    watch it and see what it produced."""
    __tablename__ = "player_videos"
    id          = Column(Integer, primary_key=True, index=True)
    player_id   = Column(Integer, ForeignKey("players.id"), nullable=False)
    coach_id    = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    video_path  = Column(String, nullable=False)
    source_kind = Column(String, default="eval")   # eval / training / game_report
    source_id   = Column(Integer, nullable=True)    # id of the eval/training/report
    label       = Column(String, nullable=True)     # optional display label
    created_at  = Column(DateTime, default=datetime.utcnow)


class Correction(Base):
    __tablename__ = "corrections"

    id            = Column(Integer, primary_key=True, index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluations.id"), nullable=False)
    coach_id      = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    pillar        = Column(String)         # which pillar is being corrected
    original_text = Column(Text)
    correction    = Column(Text, nullable=False)
    coach_weight  = Column(Integer)
    applied       = Column(Boolean, default=False)
    created_at    = Column(DateTime, default=datetime.utcnow)

    evaluation    = relationship("Evaluation", back_populates="corrections")
    coach         = relationship("Coach", back_populates="corrections")


class GenerationJob(Base):
    """Background job for long-running video-based generation (so 60+ minute
    films don't block/time out the request). The client polls for completion."""
    __tablename__ = "generation_jobs"

    id          = Column(Integer, primary_key=True, index=True)
    coach_id    = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    kind        = Column(String, nullable=False)          # 'eval' | 'team_report'
    status      = Column(String, default="processing")    # processing | done | error
    result_id   = Column(Integer, nullable=True)          # created eval/team_report id
    error       = Column(Text, nullable=True)
    progress    = Column(String, nullable=True)           # human-readable progress
    # Everything needed to run this job again from scratch. A film analysis
    # takes twenty minutes and the container it runs in can be replaced by a
    # deploy at any point; without the inputs recorded, a restart has no way to
    # pick the work back up and the coach simply loses it.
    payload     = Column(Text, nullable=True)             # JSON: the call's arguments
    # Work already finished, so a resumed run pays for the segments it has not
    # done rather than starting the film over. JSON: {"segments": {"3": "..."}}.
    partial     = Column(Text, nullable=True)
    # Guards the loop: a job that dies three times is failing for its own
    # reasons, not because of bad luck with deploys.
    attempts    = Column(Integer, default=0)
    # Whether this job's ending has been turned into a notification. Six
    # different places mark a job done; asking each of them to also announce it
    # is five chances to forget. The endpoint that reports on jobs does it
    # instead, once, whoever finished the work.
    announced   = Column(Boolean, default=False)
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TeamReport(SoftDeleteMixin, Base):
    __tablename__ = "team_reports"

    id           = Column(Integer, primary_key=True, index=True)
    coach_id     = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    output_type  = Column(String, nullable=False)
    focus_prompt = Column(Text, nullable=True)
    report_text  = Column(Text, nullable=True)
    # The team it is about, when one was picked (its staff and plays go on
    # the short version's practice sheet).
    team_id      = Column(Integer, ForeignKey("teams.id"), nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)

    coach        = relationship("Coach")
    corrections  = relationship("TeamReportCorrection", back_populates="team_report", cascade="all, delete-orphan")


class TeamReportCorrection(Base):
    __tablename__ = "team_report_corrections"

    id             = Column(Integer, primary_key=True, index=True)
    team_report_id = Column(Integer, ForeignKey("team_reports.id"), nullable=False)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    correction     = Column(Text, nullable=False)
    applied        = Column(Boolean, default=False)
    created_at     = Column(DateTime, default=datetime.utcnow)

    team_report    = relationship("TeamReport", back_populates="corrections")
    coach          = relationship("Coach")


class TrainingSession(SoftDeleteMixin, Base):
    __tablename__ = "training_sessions"

    id            = Column(Integer, primary_key=True, index=True)
    player_id     = Column(Integer, ForeignKey("players.id"), nullable=False)
    coach_id      = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    evaluation_id = Column(Integer, ForeignKey("evaluations.id"), nullable=True)
    program_text  = Column(Text)
    priorities    = Column(JSON)   # ordered list of focus areas
    # A short subject so a coach can tell two programs apart in a list. Without
    # it every row rendered as "Training Program" plus a date, and the preview
    # line was whatever the text opened with — usually the word "BRIEF:".
    title         = Column(String)
    created_at    = Column(DateTime, default=datetime.utcnow)

    # Player-facing version: once sent, the AI reformats program_text into the
    # same checklist/weekly-structure format the player's own training screens
    # parse. program_text above stays the untouched coach original.
    sent_to_player       = Column(Boolean, default=False)
    reformatting         = Column(Boolean, default=False)
    player_program_text  = Column(Text, nullable=True)
    completed_drills     = Column(JSON, default=list)

    player        = relationship("Player")
    coach         = relationship("Coach")


# ── Player-facing system ──────────────────────────────────────────────────────

class PlayerUser(Base):
    __tablename__ = "player_users"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String, nullable=False)
    email         = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    player_id     = Column(Integer, ForeignKey("players.id"), nullable=True)
    avatar        = Column(Text, nullable=True)   # base64 data URI
    country       = Column(String, nullable=True) # account location
    city          = Column(String, nullable=True)
    google_sub    = Column(String, nullable=True)  # Google account id (Sign-In)
    # Same contract as Coach.preferred_language: the app and any mail we send
    # follow it. The picker existed on the player's login and link screens long
    # before this column, so the choice was device-local and forgotten on the
    # next sign-in.
    preferred_language = Column(String, default="en")
    # Bumped when the password is reset, which invalidates every token issued
    # before it. Stateless JWTs carry no server-side record to revoke, so this
    # counter travelling inside the token is the only thing that can end a
    # session someone else is holding.
    session_epoch      = Column(Integer, default=0, nullable=False)
    # Set the moment deletion is asked for. The row stays: fifty foreign
    # keys point at coaches and ten at player_users, most of them NOT NULL
    # and many owned by other people, so a real DELETE would take a
    # colleague's shared report down with it. See api/account_deletion.py.
    deleted_at        = Column(DateTime, nullable=True, index=True)
    created_at    = Column(DateTime, default=datetime.utcnow)

    player        = relationship("Player", back_populates="player_user")
    notifications = relationship("PlayerNotification", back_populates="player_user", cascade="all, delete-orphan")
    comments      = relationship("PlayerComment", back_populates="player_user", cascade="all, delete-orphan")
    links         = relationship("PlayerUserLink", back_populates="player_user", cascade="all, delete-orphan")


class PlayerUserLink(Base):
    """A player account can be linked to multiple player profiles (one per
    coach / program / team). PlayerUser.player_id is the primary/active one."""
    __tablename__ = "player_user_links"

    id             = Column(Integer, primary_key=True, index=True)
    player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=False)
    player_id      = Column(Integer, ForeignKey("players.id"), nullable=False)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)

    player_user    = relationship("PlayerUser", back_populates="links")
    player         = relationship("Player")
    coach          = relationship("Coach")


class InviteCode(Base):
    __tablename__ = "invite_codes"

    id         = Column(Integer, primary_key=True, index=True)
    code       = Column(String, unique=True, index=True, nullable=False)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    player_id  = Column(Integer, ForeignKey("players.id"), nullable=False)
    used       = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    coach  = relationship("Coach")
    player = relationship("Player")


class LinkRequest(Base):
    __tablename__ = "link_requests"

    id             = Column(Integer, primary_key=True, index=True)
    player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=False)
    player_id      = Column(Integer, ForeignKey("players.id"), nullable=False)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=True)  # set when player requested a coach directly
    status         = Column(String, default="pending")  # pending / approved / rejected
    created_at     = Column(DateTime, default=datetime.utcnow)

    player_user = relationship("PlayerUser")
    player      = relationship("Player")


class SharedReport(Base):
    __tablename__ = "shared_reports"

    id                = Column(Integer, primary_key=True, index=True)
    evaluation_id     = Column(Integer, ForeignKey("evaluations.id"), nullable=False)
    player_user_id    = Column(Integer, ForeignKey("player_users.id"), nullable=False)
    shared_by_id      = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    share_report_text = Column(Boolean, default=True)
    share_grades      = Column(Boolean, default=False)
    share_flags       = Column(Boolean, default=False)
    share_questions   = Column(Boolean, default=False)
    # Section headings the coach switched off when sharing. An eval is shared by
    # reference — its text is read from the evaluation at view time — so the
    # choice has to live here or it is lost the moment the share is saved.
    hidden_sections   = Column(Text, nullable=True)   # JSON list of headings
    # The PROJECTION phase is the coach's; a player sees it only when the
    # coach included it when sending (api/report_sections.without_projection).
    include_projection = Column(Boolean, default=False)
    message           = Column(Text, nullable=True)
    created_at        = Column(DateTime, default=datetime.utcnow)

    evaluation  = relationship("Evaluation")
    player_user = relationship("PlayerUser")
    shared_by   = relationship("Coach")
    comments    = relationship("PlayerComment", back_populates="shared_report", cascade="all, delete-orphan")


class TeamSharedReport(Base):
    __tablename__ = "team_shared_reports"

    id             = Column(Integer, primary_key=True, index=True)
    player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=False)
    shared_by_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    output_type    = Column(String, nullable=False)
    report_text    = Column(Text, nullable=True)
    message        = Column(Text, nullable=True)
    # See SharedReport.include_projection.
    include_projection = Column(Boolean, default=False)
    created_at     = Column(DateTime, default=datetime.utcnow)

    player_user = relationship("PlayerUser")
    shared_by   = relationship("Coach")


class PlayerTraining(Base):
    __tablename__ = "player_training"

    id               = Column(Integer, primary_key=True, index=True)
    player_user_id   = Column(Integer, ForeignKey("player_users.id"), nullable=False)
    shared_report_id = Column(Integer, ForeignKey("shared_reports.id"), nullable=False)
    program_text     = Column(Text, nullable=True)
    coach_notes      = Column(Text, nullable=True)
    completed_drills = Column(JSON, default=list)   # list of completed drill keys
    created_at       = Column(DateTime, default=datetime.utcnow)
    updated_at       = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    player_user   = relationship("PlayerUser")
    shared_report = relationship("SharedReport")
    comments      = relationship("PlayerComment", back_populates="player_training", cascade="all, delete-orphan")


class TrainingCorrection(Base):
    """Save-for-later corrections on a training program — either a player's own
    (player_training_id) or a coach-sent one (training_session_id)."""
    __tablename__ = "training_corrections"

    id                  = Column(Integer, primary_key=True, index=True)
    player_training_id  = Column(Integer, ForeignKey("player_training.id"), nullable=True)
    training_session_id = Column(Integer, ForeignKey("training_sessions.id"), nullable=True)
    correction          = Column(Text, nullable=False)
    applied             = Column(Boolean, default=False)
    # On a coach-sent TrainingSession, distinguishes coach corrections (edit the
    # coach's program_text) from player corrections (edit player_program_text).
    coach_side          = Column(Boolean, default=False)
    created_at          = Column(DateTime, default=datetime.utcnow)


class PlayerComment(Base):
    __tablename__ = "player_comments"

    id                  = Column(Integer, primary_key=True, index=True)
    player_user_id      = Column(Integer, ForeignKey("player_users.id"), nullable=True)
    coach_id            = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    shared_report_id    = Column(Integer, ForeignKey("shared_reports.id"), nullable=True)
    player_training_id  = Column(Integer, ForeignKey("player_training.id"), nullable=True)
    training_session_id = Column(Integer, ForeignKey("training_sessions.id"), nullable=True)
    parent_id           = Column(Integer, ForeignKey("player_comments.id"), nullable=True)  # threaded reply
    text                = Column(Text, nullable=False)
    created_at          = Column(DateTime, default=datetime.utcnow)
    # When it was last rewritten, so a reader can tell an edited line from the
    # one they were replied to about.
    edited_at           = Column(DateTime, nullable=True)
    # Removal is recorded rather than performed: a comment somebody has already
    # replied to is a thread, and deleting the row takes the replies with it.
    # The text goes; the place it occupied stays.
    deleted_at          = Column(DateTime, nullable=True)

    player_user      = relationship("PlayerUser", back_populates="comments")
    coach            = relationship("Coach")
    shared_report    = relationship("SharedReport", back_populates="comments")
    player_training  = relationship("PlayerTraining", back_populates="comments")
    training_session = relationship("TrainingSession")


class PlayerNotification(Base):
    __tablename__ = "player_notifications"

    id             = Column(Integer, primary_key=True, index=True)
    player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=True)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    type           = Column(String, nullable=False)
    title          = Column(String, nullable=False)
    body           = Column(Text, nullable=False)
    # Optional i18n pointer. When set, clients render the translated string with
    # these params; `title`/`body` remain as the English fallback so existing
    # rows and not-yet-migrated senders keep working.
    i18n_key       = Column(String, nullable=True)
    i18n_params    = Column(JSON, nullable=True)
    read           = Column(Boolean, default=False)
    ref_id         = Column(Integer, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)

    player_user = relationship("PlayerUser", back_populates="notifications")
    coach       = relationship("Coach", back_populates="notifications")


class ShareApproval(Base):
    """Consent record: a coach wants to send a player's report to a DIFFERENT
    player. The subject player (who the report is about) must approve before it
    is sent to the recipient."""
    __tablename__ = "share_approvals"

    id                       = Column(Integer, primary_key=True, index=True)
    coach_id                 = Column(Integer, ForeignKey("coaches.id"), nullable=False)   # sender
    subject_player_id        = Column(Integer, ForeignKey("players.id"), nullable=False)    # report is about
    subject_player_user_id   = Column(Integer, ForeignKey("player_users.id"), nullable=True) # approver
    recipient_player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=False) # intended recipient
    kind                     = Column(String, default="team")     # "eval" | "team"
    output_type              = Column(String, nullable=False)
    report_text              = Column(Text, nullable=True)        # team-share payload
    message                  = Column(Text, nullable=True)
    # eval-share payload (kind == "eval")
    evaluation_id            = Column(Integer, ForeignKey("evaluations.id"), nullable=True)
    share_report_text        = Column(Boolean, default=True)
    share_grades             = Column(Boolean, default=True)
    share_flags              = Column(Boolean, default=True)
    share_questions          = Column(Boolean, default=True)
    hidden_sections          = Column(Text, nullable=True)        # JSON list of withheld headings
    include_projection       = Column(Boolean, default=False)
    status                   = Column(String, default="pending")  # pending / approved / rejected
    created_at               = Column(DateTime, default=datetime.utcnow)


class ReportTranslation(Base):
    """Cached translation of a report's text into one language.

    Reports are written in whatever language the coach used at generation time and
    kept as the source of truth. When someone reads one in a different language we
    translate on view and cache it here, keyed by the SOURCE text's hash so an
    edited/regenerated report invalidates itself instead of serving a stale copy.
    """
    __tablename__ = "report_translations"

    id          = Column(Integer, primary_key=True, index=True)
    report_type = Column(String, nullable=False)   # eval / team_report / game / game_session / game_report / training
    report_id   = Column(Integer, nullable=False)
    lang        = Column(String, nullable=False)   # BCP-47 primary tag
    source_hash = Column(String, nullable=False)   # sha256 of the source text
    text        = Column(Text, nullable=False)
    created_at  = Column(DateTime, default=datetime.utcnow)


class Feedback(Base):
    """In-app feedback from a coach.

    Stored before it is emailed, and kept afterwards: the email is a nudge, the
    row is the record. The digest reads these rows, so losing them to a failed
    send would lose the input the priorities email is built from.
    """
    __tablename__ = "feedback"

    id          = Column(Integer, primary_key=True, index=True)
    coach_id    = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    text        = Column(Text, nullable=False)
    # Context that makes a report actionable without having to ask.
    screen      = Column(String, nullable=True)   # where they were when they wrote it
    app_version = Column(String, nullable=True)
    platform    = Column(String, nullable=True)   # ios / android / web
    language    = Column(String, nullable=True)   # so a non-English report is readable in context
    # Screenshots, as a JSON array of base64 data URIs — the same shape as an
    # avatar. A photo of the problem says in one glance what a paragraph
    # struggles to, and these are small enough to live beside the text rather
    # than depending on object storage that is not yet proven.
    images      = Column(Text, nullable=True)
    # Filled by the digest pass, not at submit time — categorising on submit
    # would put an AI call in the way of the coach's tap.
    category    = Column(String, nullable=True)   # bug / confusing / feature / praise / other
    priority    = Column(String, nullable=True)   # must_have / nice_to_have
    summary     = Column(Text, nullable=True)     # one-line normalisation for the digest
    emailed     = Column(Boolean, default=False)  # the immediate notification went out
    digested_at = Column(DateTime, nullable=True) # included in a priorities email
    created_at  = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach")


class CoachNotification(Base):
    __tablename__ = "coach_notifications"

    id         = Column(Integer, primary_key=True, index=True)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    title      = Column(String, nullable=False)
    body       = Column(Text, nullable=False)
    # Same contract as PlayerNotification: i18n_key points at a "notifs.<name>"
    # base with .title/.body underneath, rendered by the reader's client in the
    # reader's language. title/body stay as the English fallback for rows
    # written before a sender was migrated.
    i18n_key   = Column(String, nullable=True)
    i18n_params = Column(JSON, nullable=True)
    read       = Column(Boolean, default=False)
    ref_id     = Column(Integer, nullable=True)
    type       = Column(String, nullable=False, default="info")
    created_at = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach", foreign_keys=[coach_id], back_populates="coach_notifications")


class StaffSharedReport(Base):
    __tablename__ = "staff_shared_reports"

    id               = Column(Integer, primary_key=True, index=True)
    report_type      = Column(String, nullable=False)   # eval / game / team_training / team_report / training
    report_id        = Column(Integer, nullable=False)
    sender_id        = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    recipient_id     = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    allow_regenerate = Column(Boolean, default=False)
    regenerated_text = Column(Text, nullable=True)
    # When set, this is a frozen, section-filtered snapshot of the report at
    # share time. Used when the sender does NOT allow regeneration so the
    # recipient sees exactly the controlled copy instead of the live report.
    frozen_text      = Column(Text, nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow)

    # Headings the sender unticked when sharing, as a JSON list. Kept apart
    # from frozen_text so that hiding a section and freezing the report stop
    # being the same switch: the report can go on updating with those sections
    # still left out.
    hidden_sections  = Column(Text, nullable=True)
    # id of the recipient's OWN "Updated ___" copy once they regenerate/correct
    # it (points to the appropriate table for report_type). Lets the viewer and
    # Recents surface the updated version distinctly from the original.
    updated_report_id = Column(Integer, nullable=True)
    # Where a request-to-share-back stands: pending / approved / declined, or
    # NULL when no request was ever made. Recorded because the outcome was
    # previously only held in the responding coach's session — reload the app
    # and a resolved request offered its Approve and Deny buttons again.
    request_status   = Column(String, nullable=True)

    sender    = relationship("Coach", foreign_keys=[sender_id])
    recipient = relationship("Coach", foreign_keys=[recipient_id])
    comments  = relationship("StaffReportComment", back_populates="shared_report", cascade="all, delete-orphan")


class SharedReportCorrection(Base):
    """A recipient's running list of corrections for a report shared with them.
    'Apply Corrections' saves one; 'Apply & Regenerate' runs the AI over all
    un-applied corrections to produce the recipient's own Updated copy."""
    __tablename__ = "shared_report_corrections"
    id         = Column(Integer, primary_key=True, index=True)
    shared_id  = Column(Integer, ForeignKey("staff_shared_reports.id"), nullable=False)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    correction = Column(Text, nullable=False)
    applied    = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class StaffReportComment(Base):
    __tablename__ = "staff_report_comments"

    id               = Column(Integer, primary_key=True, index=True)
    shared_report_id = Column(Integer, ForeignKey("staff_shared_reports.id"), nullable=False)
    author_id        = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    text             = Column(Text, nullable=False)
    target           = Column(String, default="original")  # "original" | "updated"
    created_at       = Column(DateTime, default=datetime.utcnow)
    # The comment this one answers, so a reply can be read against what it is
    # replying to rather than only by where it sits in the list.
    parent_id        = Column(Integer, ForeignKey("staff_report_comments.id"), nullable=True)
    edited_at        = Column(DateTime, nullable=True)
    deleted_at       = Column(DateTime, nullable=True)

    shared_report = relationship("StaffSharedReport", back_populates="comments")
    author        = relationship("Coach")


class CoachPreference(Base):
    """Something a coach has taught BloomPrint by correcting a report.

    A correction is a coach saying what this report should have paid attention
    to. Verifying it against the film fixes one report; remembering it is what
    stops them writing the same note again next week.

    Scope is the team it was made about, or the whole program when there is no
    team in view. Both apply together and are not in competition: a coach has a
    general idea of how they play and a specific plan for a given opponent.

    Kept per COACH. What this one cares about is theirs, not a fact about
    basketball, and nobody else's reports change because of it.
    """
    __tablename__ = "coach_preferences"

    id         = Column(Integer, primary_key=True, index=True)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    # NULL means it applies to everything this coach generates.
    team_id    = Column(Integer, ForeignKey("teams.id"), nullable=True)
    text       = Column(Text, nullable=False)
    # Where it came from, so the list can say. "correction" today.
    source     = Column(String, default="correction")
    # Teams evolve across a season; a coach can switch one off without losing
    # the record of having made it.
    active     = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach", foreign_keys=[coach_id])
    team  = relationship("Team", foreign_keys=[team_id])


class GameReport(SoftDeleteMixin, Base):
    __tablename__ = "game_reports"

    id                = Column(Integer, primary_key=True, index=True)
    coach_id          = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    title             = Column(String, nullable=True)
    mode              = Column(String, default="vs_opponent")  # vs_opponent / my_program / opponent_only
    my_team_id        = Column(Integer, ForeignKey("teams.id"), nullable=True)
    opponent_team_id  = Column(Integer, ForeignKey("teams.id"), nullable=True)
    opponent_name     = Column(String, nullable=True)
    # Free-text name for "Opponent A" in opponent-vs-opponent mode (when A isn't
    # one of the coach's saved teams). Opponent B uses opponent_name.
    opponent_a_name   = Column(String, nullable=True)
    # When the game on this packet's film was played. Optional, and asked
    # rather than derived: it is the one thing that can tell two fixtures
    # against the same team apart, and without it no film is offered a link to
    # a tracked game at all.
    game_date         = Column(DateTime, nullable=True)
    # Additional teams for a multi-team (3+) MATCH-UP, comma-separated tokens:
    # "t<id>" for a saved team, or a free-text opponent name.
    extra_teams       = Column(Text, nullable=True)
    output_type       = Column(String, default="coaching_report")
    focus_prompt      = Column(Text, nullable=True)
    box_score         = Column(Text, nullable=True)
    scouting_notes    = Column(Text, nullable=True)
    report_text       = Column(Text, nullable=True)
    created_at        = Column(DateTime, default=datetime.utcnow)
    updated_at        = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    coach         = relationship("Coach")
    my_team       = relationship("Team", foreign_keys=[my_team_id])
    opponent_team = relationship("Team", foreign_keys=[opponent_team_id])
    clips         = relationship("GameReportClip", back_populates="game_report", cascade="all, delete-orphan")
    corrections   = relationship("GameReportCorrection", back_populates="game_report", cascade="all, delete-orphan")
    versions      = relationship("GameReportVersion", back_populates="game_report",
                                 cascade="all, delete-orphan", order_by="GameReportVersion.updated_at.desc()")


class GameReportVersion(Base):
    """A generated report saved inside a packet, keyed by the selection of report
    types (output_type signature). Generating the same selection overwrites its
    version; a new selection is saved as a separate version. So a packet keeps a
    history — one entry per distinct report-type combination."""
    __tablename__ = "game_report_versions"

    id             = Column(Integer, primary_key=True, index=True)
    game_report_id = Column(Integer, ForeignKey("game_reports.id"), nullable=False)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    output_type    = Column(String, nullable=False)   # the selection signature
    report_text    = Column(Text, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    updated_at     = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    game_report    = relationship("GameReport", back_populates="versions")


class GameReportCorrection(Base):
    __tablename__ = "game_report_corrections"

    id             = Column(Integer, primary_key=True, index=True)
    game_report_id = Column(Integer, ForeignKey("game_reports.id"), nullable=False)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    correction     = Column(Text, nullable=False)
    applied        = Column(Boolean, default=False)
    created_at     = Column(DateTime, default=datetime.utcnow)

    game_report    = relationship("GameReport", back_populates="corrections")
    coach          = relationship("Coach")


class FilmPlayerEvent(Base):
    """One thing one player was seen doing in a film: a drive, a shot, a cut.

    Logged while the film is watched (video_vision/player_events.py), counted
    into tendencies by api/tendencies.py. A player is who the film shows —
    uniform colour and jersey number; which TEAM a colour is lives on the clip
    (GameReportClip.uniforms), so correcting "Duke was in white" re-files every
    event at once rather than rewriting them.
    """
    __tablename__ = "film_player_events"

    id       = Column(Integer, primary_key=True, index=True)
    clip_id  = Column(Integer, ForeignKey("game_report_clips.id"), nullable=False, index=True)
    uniform  = Column(String, nullable=False)       # as logged: "white", "dark blue"
    jersey   = Column(String, nullable=False)
    t_sec    = Column(Integer, nullable=True)        # film timestamp
    ev       = Column(String, nullable=False)        # drive / shot / pnr / post / transition / off_ball / defense
    data     = Column(JSON, nullable=True)           # the event's fields: dir, end, res, zone, ...


class GameReportClip(Base):
    __tablename__ = "game_report_clips"

    id             = Column(Integer, primary_key=True, index=True)
    game_report_id = Column(Integer, ForeignKey("game_reports.id"), nullable=False)
    video_path     = Column(String, nullable=False)
    label          = Column(String, nullable=False)  # 'my_team' or 'opponent'
    # The team this film is actually of. `label` only says which side, which is
    # not enough for an opponent-vs-opponent packet where both films are the
    # opponent — and "Opponent Film" is not what a coach called the team.
    team_name      = Column(String, nullable=True)
    # The report type the film was actually watched AS, recorded when the
    # analysis was asked for. The packet's own output_type is a live setting a
    # coach changes between generations, so reading it later says what the
    # packet is FOR now, not what this film was read as — a Game Analysis
    # sitting in a packet since retyped to Coaching + Scouting was labelled as
    # both of those and was neither.
    output_type    = Column(String, nullable=True)
    analysis_text  = Column(Text, nullable=True)
    # Who wore what, as {colour: team name}: given at upload, or confirmed
    # afterwards from the colours the film was logged with. Until it is set, a
    # film's player events belong to nobody and count toward no one.
    uniforms       = Column(JSON, nullable=True)
    # The two jersey colours seen in a few frames as the film went up, offered
    # to the coach as choices; and whether they answered (or skipped).
    colours_detected = Column(JSON, nullable=True)
    uniforms_answered = Column(Boolean, nullable=True)
    # The film was watched with a player-by-player log (films from before that
    # have none, and are not asked about uniforms).
    player_events  = Column(Boolean, nullable=True)
    # Cut from several games: team colours are per clip (FilmSegment).
    segmented = Column(Boolean, default=False)
    # The tracked game this film is OF, once the coach has confirmed it.
    #
    # A film and a box score of the same night are two readings of one game,
    # and neither is much use to the other while nothing says they belong
    # together: the analysis cannot cite the numbers, and a scouting report
    # built from the numbers cannot say what the film showed. Never guessed —
    # a link is suggested from the teams and the date and then confirmed, and
    # the coach can answer "not one of these".
    game_id        = Column(Integer, ForeignKey("game_sessions.id"), nullable=True)
    # The coach was asked about this packet's films and said none of them
    # belong to a tracked game. Remembered so the question is asked once a
    # session rather than every time the packet is opened.
    link_declined  = Column(Boolean, default=False)
    created_at     = Column(DateTime, default=datetime.utcnow)

    game_report = relationship("GameReport", back_populates="clips")
    game        = relationship("GameSession", foreign_keys=[game_id])


class GameSession(SoftDeleteMixin, Base):
    __tablename__ = "game_sessions"
    id = Column(Integer, primary_key=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True)
    # The one-off repair that turned this game's stat rows into roster players
    # has run. Recorded so it cannot run twice: it files players by side onto
    # this game's team, which is wrong when the box score is for two teams that
    # are both somebody else's, and re-running it undid the coach's deletions.
    roster_backfilled = Column(Boolean, default=False)
    opponent_name = Column(String, nullable=False)
    date = Column(DateTime, default=datetime.utcnow)
    location = Column(String, nullable=True)
    our_score = Column(Integer, nullable=True)
    opponent_score = Column(Integer, nullable=True)
    season_phase = Column(String, default="regular")
    season_year = Column(String, nullable=True)
    tracking_mode = Column(String, default="live")  # live / post
    # Game clock / period structure, set from competition level at creation.
    competition_level = Column(String, nullable=True)
    period_format = Column(String, default="quarters")   # quarters / halves
    num_periods = Column(Integer, default=4)             # 4 quarters, or 2 halves
    period_seconds = Column(Integer, default=480)        # length of each period
    status = Column(String, default="in_progress")
    ai_scouting_report = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # A game that was shared with this coach and has stopped being live — the
    # sender deleted it, took the share back, or left. It is a copy of how the
    # game last stood, and it never changes again. See shared_games.py.
    frozen_from_game_id = Column(Integer, nullable=True, index=True)
    frozen_from = Column(String, nullable=True)   # the coach it came from
    frozen_at = Column(DateTime, nullable=True)
    # The shared game clock, so everyone tracking a live game runs the same
    # one. `clock_remaining` is what the clock read at `clock_updated_at`; while
    # it runs, the time since then comes off it. NULL until someone touches it.
    clock_period = Column(Integer, nullable=True)       # 1-based; past num_periods is OT
    clock_remaining = Column(Integer, nullable=True)    # seconds
    clock_running = Column(Boolean, nullable=True)
    clock_updated_at = Column(DateTime, nullable=True)

    coach = relationship("Coach")
    player_stats = relationship("GamePlayerStat", back_populates="game", cascade="all, delete-orphan")
    lineup_events = relationship("LineupEvent", back_populates="game", cascade="all, delete-orphan")


class LivePresence(Base):
    """Who is in a live game's tracker right now, and on which side.

    One row per coach per game, touched by the tracker's heartbeat. Someone is
    "in" the game while their row was touched in the last LIVE_PRESENCE_SECONDS;
    leaving deletes it. Nothing else reads it, so a stale row costs nothing.
    """
    __tablename__ = "live_presence"
    __table_args__ = (UniqueConstraint("game_id", "coach_id", name="uq_live_presence_game_coach"),)

    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    side = Column(String, default="our")          # our / opponent
    started_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)


class GameScoutingReport(Base):
    """A coach's OWN scouting report for a game. Each coach who can access a
    game (owner or team staff) gets their own private report; they can then
    share it with staff/teams/players if they choose. One per (game, coach)."""
    __tablename__ = "game_scouting_reports"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    report_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GameScoutingCorrection(Base):
    """Coach-added context/adjustments layered on top of the stat-derived
    scouting report. Apply & Regenerate rebuilds the report from the box score
    PLUS these corrections — the qualitative detail the stats can't capture."""
    __tablename__ = "game_scouting_corrections"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    correction = Column(Text, nullable=False)
    applied = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class GameSessionReportVersion(Base):
    """A previous wording of a coach's scouting or game report for a game.

    Regenerating used to overwrite. That was survivable while every
    regeneration was rebuilt from the box score — the report could always be
    made again from its sources. It is not survivable now that a regeneration
    EDITS the report: an edit that goes wrong takes the report with it, and
    there is nothing to rebuild from because the wording was the work.

    One row per generation, newest kept; the packet has had this for its own
    reports all along.
    """
    __tablename__ = "game_session_report_versions"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    # "scouting" or "game_report" — the two reports a game carries.
    kind = Column(String, nullable=False)
    report_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class GameFullReport(Base):
    """A coach's OWN full GAME REPORT for a game (our team + opponent combined),
    distinct from the opponent-only scouting report. Per (game, coach); the coach
    can layer context on it, regenerate, share, and it feeds game packets."""
    __tablename__ = "game_full_reports"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    report_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GameSessionReportCorrection(Base):
    """Coach-added context/adjustments layered on top of the stat-derived full
    game report for a GameSession (distinct from GameReportCorrection, which
    belongs to the packet GameReport). Apply & Regenerate rebuilds the report
    from the box score PLUS these corrections."""
    __tablename__ = "game_session_report_corrections"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    correction = Column(Text, nullable=False)
    applied = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class PlayCall(Base):
    """One possession of play calling: what was called, against what, and
    whether it scored.

    Recorded live or read from a sheet after the game (see api/play_calling.py).
    `side` is which team had the ball. Points come from the stats linked to it
    when tracked live (GamePlayerStat.possession_id), or from the sheet on an
    import; `points` holds the result either way so the numbers read one column.
    """
    __tablename__ = "play_calls"

    id         = Column(Integer, primary_key=True, index=True)
    game_id    = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    side       = Column(String, nullable=False)            # our / opponent: who had the ball
    quarter    = Column(Integer, nullable=False)           # weight bucket: 1-4, 5+ overtimes
    seq        = Column(Integer, nullable=False, default=0)  # order within the game
    play       = Column(String, nullable=False)            # catalog name, e.g. "Drag", "Unknown"
    play_type  = Column(String, nullable=False, default="half_court")
    defense    = Column(String, nullable=True)             # "Man", "2-3"; None when not noted
    result     = Column(String, nullable=True)             # score / no_score; None while open
    points     = Column(Integer, nullable=True)            # None: scored, points not known
    # How it ended, when known: made2, made3, and1_2, and1_3, ft, miss2, miss3,
    # turnover, ft_miss, other. With free throws, how many of how many.
    ended      = Column(String, nullable=True)
    ft_made    = Column(Integer, nullable=True)
    ft_att     = Column(Integer, nullable=True)
    player_name = Column(String, nullable=True)            # who scored / ended it
    source     = Column(String, default="live")            # live / import
    logged_by  = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PlayCallingReport(Base):
    """A coach's own Play Calling Efficiency report for a game, and the
    context they gave it. One per (game, coach), like the game report."""
    __tablename__ = "play_calling_reports"

    id          = Column(Integer, primary_key=True, index=True)
    game_id     = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    coach_id    = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    report_text = Column(Text, nullable=True)
    context     = Column(Text, nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PlayCatalogEntry(Base):
    """A named play, kept for quick selection next time.

    A team's own plays belong to the team (`team_id`), so the whole staff sees
    them; plays named while scouting an opponent belong to that opponent under
    the coach whose program scouts them (`coach_id` + `opponent`). Added the
    first time a name is used; `aliases` are the short forms a sheet uses.
    """
    __tablename__ = "play_catalog"

    id         = Column(Integer, primary_key=True, index=True)
    team_id    = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=True, index=True)
    opponent   = Column(String, nullable=True)
    name       = Column(String, nullable=False)
    play_type  = Column(String, nullable=False, default="half_court")
    aliases    = Column(JSON, nullable=True)
    uses       = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class DefenseCatalogEntry(Base):
    """A defense a coach has named beyond the standard ones (shared by all
    their teams and opponents)."""
    __tablename__ = "defense_catalog"

    id         = Column(Integer, primary_key=True, index=True)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False, index=True)
    name       = Column(String, nullable=False)
    uses       = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class StatDuplicate(Base):
    """A stat a second tracker logged that another had already logged.

    Same team, same player, same stat, within seconds, from someone else: the
    same basket seen twice. It is kept here rather than counted, so the score
    and the player's grade take it once; "Count it" makes it a real stat for
    the rare time it really was a second one.
    """
    __tablename__ = "stat_duplicates"

    id          = Column(Integer, primary_key=True, index=True)
    game_id     = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    original_id = Column(Integer, ForeignKey("game_player_stats.id"), nullable=True)
    payload     = Column(JSON, nullable=False)   # player_name, is_opponent, quarter, stat_name
    logged_by   = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    counted     = Column(Boolean, default=False)
    created_at  = Column(DateTime, default=datetime.utcnow)


class GameTally(Base):
    """A running count kept per team per quarter: offensive rebounds, from
    play-calling tracking or a sheet's tallies."""
    __tablename__ = "game_tallies"
    __table_args__ = (UniqueConstraint("game_id", "side", "quarter", "stat", name="uq_game_tally"),)

    id      = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    side    = Column(String, nullable=False)       # our / opponent
    quarter = Column(Integer, nullable=False)      # 0 when the sheet gives the whole game
    stat    = Column(String, nullable=False)       # "orb"
    count   = Column(Integer, nullable=False, default=0)


class GamePlayerStat(Base):
    __tablename__ = "game_player_stats"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True)
    player_name = Column(String, nullable=False)
    # As the sheet printed it. Kept on the stat row rather than looked up from
    # the roster, because a box score is often the only place an opponent's
    # number is ever written down.
    jersey_number = Column(String, nullable=True)
    is_opponent = Column(Boolean, default=False)
    quarter = Column(Integer, nullable=False)
    stat_name = Column(String, nullable=False)
    stat_category = Column(String, nullable=False)
    raw_points = Column(Float, nullable=False)
    quarter_multiplier = Column(Float, default=1.0)
    weighted_points = Column(Float, nullable=False)
    count = Column(Integer, default=1)
    # "live" for stats tapped in during a game, "import" for a box score read
    # from a file. Re-importing replaces the previous import for that game
    # without touching anything the coach tracked live.
    source = Column(String, default="live")
    created_at = Column(DateTime, default=datetime.utcnow)
    # The play-calling possession this stat happened in (live tracking), and
    # who logged it — the second is what lets two trackers' copies of one
    # basket be told apart from two baskets.
    possession_id = Column(Integer, ForeignKey("play_calls.id"), nullable=True)
    logged_by = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    # Where it was tapped live: "pad" (Stats), "pc" (Play Calling), or both —
    # the same basket tapped in each is one stat that both have claimed.
    sources = Column(String, nullable=True)
    # What the game clock read when it was tapped live (seconds left in the
    # period), so Recent can say "Q1 5:32" rather than how long ago.
    game_clock = Column(Integer, nullable=True)

    game = relationship("GameSession", back_populates="player_stats")
    player = relationship("Player")


class LineupEvent(Base):
    __tablename__ = "lineup_events"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True)
    player_name = Column(String, nullable=False)
    is_opponent = Column(Boolean, default=False)
    event_type = Column(String, nullable=False)
    quarter = Column(Integer, nullable=False)
    timestamp_seconds = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    game = relationship("GameSession", back_populates="lineup_events")


class GamePlayEvent(Base):
    """One line of a play-by-play: what happened, when, and the score after it.

    A box score is a total; this is the game in order. It is the only thing that
    can answer when a lead was biggest, how long a team led, how many times the
    lead changed, or how many points came off turnovers — questions a coach asks
    constantly and which no amount of totals can reach.
    """
    __tablename__ = "game_play_events"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    # Order within the game. Kept explicitly: a file may give a clock, a
    # sequence number, or only the order of its rows.
    sequence = Column(Integer, nullable=False, default=0)
    period = Column(Integer, nullable=True)
    # Seconds REMAINING in the period, as a game clock reads.
    clock_seconds = Column(Float, nullable=True)
    is_opponent = Column(Boolean, nullable=True)
    player_name = Column(String, nullable=True)
    # The event as the file described it, kept verbatim so nothing is lost in
    # translation to our vocabulary.
    description = Column(Text, nullable=True)
    points = Column(Integer, nullable=False, default=0)
    # The running score AFTER this event, when the file states it.
    our_score = Column(Integer, nullable=True)
    opponent_score = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class GameShot(Base):
    """Where a shot was taken from.

    x and y are percentages of the full court, 0-100, origin at the top-left of
    the half the shot was taken in — a fraction rather than feet, because files
    disagree about court dimensions and every renderer wants a fraction anyway.
    """
    __tablename__ = "game_shots"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    is_opponent = Column(Boolean, nullable=False, default=False)
    player_name = Column(String, nullable=True)
    period = Column(Integer, nullable=True)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)
    made = Column(Boolean, nullable=False, default=False)
    points = Column(Integer, nullable=True)      # 2 or 3, when the file says
    created_at = Column(DateTime, default=datetime.utcnow)


class GameTeamAdvanced(Base):
    """The team-totals panel a box score often prints beside the player rows.

    Points off turnovers, fast-break points and the rest cannot be worked out
    from a box score — they need possession context — but sheets frequently
    state them outright. Stored when stated, absent when not; never inferred.
    """
    __tablename__ = "game_team_advanced"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    is_opponent = Column(Boolean, nullable=False, default=False)
    # The basic totals as the sheet prints them. These are NOT the sum of the
    # player rows and are not meant to be: a box score credits team rebounds and
    # team turnovers to the team, so the official total is legitimately higher
    # than anything the named players add up to. Summing the players left the
    # team comparison a few rebounds and turnovers short of the sheet every
    # time, which reads as the import having got it wrong.
    pts = Column(Integer, nullable=True)
    reb = Column(Integer, nullable=True)
    oreb = Column(Integer, nullable=True)
    dreb = Column(Integer, nullable=True)
    ast = Column(Integer, nullable=True)
    stl = Column(Integer, nullable=True)
    blk = Column(Integer, nullable=True)
    tov = Column(Integer, nullable=True)
    pf = Column(Integer, nullable=True)

    points_off_turnovers = Column(Integer, nullable=True)
    fast_break_points = Column(Integer, nullable=True)
    second_chance_points = Column(Integer, nullable=True)
    points_in_paint = Column(Integer, nullable=True)
    bench_points = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class GameMinutesPlayed(Base):
    """The parts of a player's box-score line that are not countable stats.

    Minutes, plus-minus and efficiency are printed on every real box score and
    none of them is a tally of events, so they have no place in GamePlayerStat
    — a plus-minus is not worth grade points and cannot be summed across
    quarters. They live here, one row per player per game, read straight off
    the sheet.

    Minutes matter beyond the sheet: grading weights a player's work by how
    long they were on the floor, and with none recorded every player was
    treated as having played exactly twenty.
    """
    __tablename__ = "game_minutes_played"
    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=False)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True)
    player_name = Column(String, nullable=False)
    is_opponent = Column(Boolean, default=False)
    minutes_played = Column(Float, default=0.0)
    # Both nullable and both meaning "the sheet did not say", which is not the
    # same as zero — a plus-minus of 0 is a real result.
    plus_minus = Column(Float, nullable=True)
    efficiency = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class OpponentNote(Base):
    __tablename__ = "opponent_notes"

    id            = Column(Integer, primary_key=True, index=True)
    coach_id      = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    opponent_name = Column(String, nullable=False)
    note_text     = Column(Text, nullable=False)
    created_at    = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach")


class ScoutInsight(Base):
    """One sentence about what a team's numbers actually mean.

    Written on demand — when a coach opens a scouting page, or taps a player on
    it — and kept. The averages say what somebody did; this says what to do
    about it. `subject` is a player's name, or one of "offense" / "defense" /
    "weak" for the three team sections.

    `games` records how many were behind the sentence, so a stored one written
    from two games can be replaced once there are four rather than quietly
    describing a smaller sample than the page beside it shows.

    `material` does the same job for everything WRITTEN about the team — the
    packet reports and film breakdowns. Games alone missed it: a coach could
    produce a full packet about a team and the sentence beside it would still
    be the one written before any of it existed, with nothing to say so.
    """
    __tablename__ = "scout_insights"

    id          = Column(Integer, primary_key=True, index=True)
    coach_id    = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    team_name   = Column(String, nullable=False, index=True)
    # How many written pieces about the team the sentence was based on.
    material    = Column(Integer, default=0)
    subject     = Column(String, nullable=False, index=True)
    insight     = Column(Text, nullable=False)
    games       = Column(Integer, default=0)
    # Which games the sentence was written from, as a fingerprint of their ids.
    # A scouting page can be narrowed to a date range, and a sentence written
    # from all of a team's games must not be shown for last month's, or the
    # other way round. Keyed by the games rather than by the range, so two
    # ranges that hold the same games share one sentence, and a range that
    # rolls forward a day without taking in a new game costs nothing. Null on
    # rows written before this existed, which are all-time sentences and are
    # recognised by their game count until they are next used.
    # No index: lookups are already narrowed by coach, team and subject, and an
    # index here would exist on a fresh database but never on production, where
    # the column arrives through ADDITIVE_COLUMNS and nothing adds one.
    games_key   = Column(String, nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach")


class PlayerLook(Base):
    """What the app has learned about how a player looks on film.

    Built from clips the coach confirmed (or the analysis was sure of): every
    number they have worn, visible traits with how often each was seen (build,
    hair, headband, sleeve, shoes, handedness — never skin colour or faces),
    and a few reference frames of them. Read by the next highlight tape, so
    each one needs fewer questions than the last (video_vision/identify.py).
    """
    __tablename__ = "player_looks"
    id = Column(Integer, primary_key=True, index=True)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    team_name = Column(String, nullable=True)
    player_name = Column(String, nullable=True)
    numbers = Column(JSON, default=list)
    traits = Column(JSON, default=dict)          # {"white headband": 3, ...}
    refs = Column(JSON, default=list)            # storage refs of reference crops, newest last
    confirmed = Column(Integer, default=0)       # clips it has learned from
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class FilmSegment(Base):
    """One clip of a Game Report film that is cut from several games, with
    which team wore which colour in it. `colours` is what was decided — by
    the analysis when `sure`, else by the coach (`answer`). Events in the clip
    are filed under teams through it when they are read (api/tendencies.py),
    so an answer given after the analysis still counts.
    """
    __tablename__ = "film_segments"
    id = Column(Integer, primary_key=True, index=True)
    clip_id = Column(Integer, ForeignKey("game_report_clips.id"), nullable=False, index=True)
    idx = Column(Integer, nullable=False)
    start = Column(Float, nullable=False)
    end = Column(Float, nullable=False)
    seen = Column(JSON, nullable=True)          # colours on the floor
    colours = Column(JSON, nullable=True)       # {colour: team name | "neither"}
    sure = Column(Boolean, default=False)
    answer = Column(String, nullable=True)      # answered / skip
    thumb_ref = Column(String, nullable=True)


class TeamLook(Base):
    """The colours a team has been seen in, and how often — learned from clips
    that were sure or that the coach answered, read by the next tape."""
    __tablename__ = "team_looks"
    id = Column(Integer, primary_key=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    team_name = Column(String, nullable=False)
    colours = Column(JSON, default=dict)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class FilmPlayerTap(Base):
    """A frame the coach is asked to tap the player in (video_vision/tracking.py).

    Player film read clip by clip: the coach taps the player once, in one of
    the first clips, and the app follows them from there. A second round asks
    about clips it could not settle. `boxes` are everyone found in the frame,
    [x1, y1, x2, y2] in 0..1; `answer` is the box tapped (1-based), 0 for "not
    in this frame", None while unanswered.
    """
    __tablename__ = "film_player_taps"
    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("generation_jobs.id"), nullable=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    round = Column(Integer, default=1)
    idx = Column(Integer, nullable=False)
    clip = Column(Integer, nullable=True)
    t = Column(Float, nullable=True)
    boxes = Column(JSON, nullable=True)
    thumb_ref = Column(String, nullable=True)
    answer = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class FilmClipCheck(Base):
    """One clip of a highlight tape and whether it is the player.

    Made while the film is analysed. `present` is what the analysis decided;
    `answer` is the coach's, for the clips it was unsure of. Unanswered unsure
    clips are left out of the counts.
    """
    __tablename__ = "film_clip_checks"
    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("generation_jobs.id"), nullable=True, index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluations.id"), nullable=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True)
    clip = Column(Integer, nullable=False)
    film = Column(Integer, default=0)
    start = Column(Float, nullable=True)
    end = Column(Float, nullable=True)
    present = Column(String, nullable=True)      # yes / no / unsure
    uni = Column(String, nullable=True)
    no = Column(String, nullable=True)
    traits = Column(JSON, nullable=True)
    box = Column(JSON, nullable=True)
    thumb_ref = Column(String, nullable=True)
    answer = Column(String, nullable=True)       # yes / no / skip (the coach's)
    created_at = Column(DateTime, default=datetime.utcnow)


class ShortVersion(Base):
    """The short version of a report: the one page a staff hands out.

    Made from the standard text and kept beside it, never instead of it.
    `source_hash` is the text it was made from; when the report's text changes
    the hashes differ and it is made again, so a correction or a regenerate
    can never leave a stale one-pager behind. `data` is structured (a practice
    plan, a checklist) so it can be laid out and printed, not just read.
    """
    __tablename__ = "short_versions"
    __table_args__ = (UniqueConstraint("kind", "ref_id", name="uq_short_kind_ref"),)
    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String, nullable=False)          # training / team_report / packet_training
    ref_id = Column(Integer, nullable=False)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    status = Column(String, nullable=False, default="making")   # making / ready / failed
    data = Column(JSON, nullable=True)
    source_hash = Column(String, nullable=True)
    # The coach edited or corrected it: kept when the standard text changes.
    edited = Column(Boolean, default=False)
    error = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PlayerProjection(Base):
    """A player's living projection: who they will be in 4-5 years, read from
    everything on file (reports, film, tracked games, injuries).

    One per player, shared by everyone who can open the player. Remade on
    demand and whenever a new report on the player is saved. `evidence` is the
    count of what it was made from, which sets the confidence meter; `previous`
    is the projection it replaced, so the next one can say what changed.
    """
    __tablename__ = "player_projections"
    id = Column(Integer, primary_key=True, index=True)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=False, unique=True, index=True)
    status = Column(String, nullable=False, default="making")   # making / ready / failed
    data = Column(JSON, nullable=True)
    evidence = Column(JSON, nullable=True)
    previous = Column(JSON, nullable=True)
    # Asked again while one was being made: make one more when it finishes.
    again = Column(Boolean, default=False)
    error = Column(Text, nullable=True)
    made_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PlayerInjury(Base):
    """One injury, as a team's injury report lists it.

    A roster player's is keyed by player_id. A player known only by name — an
    opponent on Scout, a name off a box score — is keyed by the team's name and
    the player's, within the coach who logged it (coach_id). Current means not
    cleared and not returned; everything else is the recent history.
    """
    __tablename__ = "player_injuries"
    id = Column(Integer, primary_key=True, index=True)
    player_id = Column(Integer, ForeignKey("players.id"), nullable=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)    # who logged it
    team_name = Column(String, nullable=True)                               # name-keyed players
    player_name = Column(String, nullable=False)
    # out / dtd / questionable / playing_through / cleared
    status = Column(String, nullable=False, default="out")
    body_part = Column(String, nullable=True)       # "Hamstring"
    side = Column(String, nullable=True)            # left / right / both
    description = Column(String, nullable=True)     # "Soreness", "Bruise", "Grade 1 strain"
    injured_on = Column(Date, nullable=True)
    expected_return = Column(Date, nullable=True)
    returned_on = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    source = Column(String, nullable=True)          # manual / import
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class OpponentPlayer(Base):
    __tablename__ = "opponent_players"
    id = Column(Integer, primary_key=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    opponent_name = Column(String, nullable=False)
    player_name = Column(String, nullable=False)
    jersey_number = Column(String, nullable=True)
    position = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class GameWhiteboard(Base):
    __tablename__ = "game_whiteboards"
    id = Column(Integer, primary_key=True, index=True)
    # NULL means the coach's playbook rather than one game's board.
    #
    # The playbook used a sentinel game_id of 0, and no game session has id 0.
    # SQLite does not enforce foreign keys by default so it saved locally; the
    # deployed Postgres does, so every playbook save violated the constraint and
    # answered 500. A foreign key permits NULL, which is what "belongs to no
    # game" actually means.
    game_id = Column(Integer, ForeignKey("game_sessions.id"), nullable=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    name = Column(String, default="Untitled Board")
    court_type = Column(String, default="full")  # full, half, three_quarter
    data = Column(Text, default="[]")  # JSON array of strokes/shapes
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    coach = relationship("Coach")


class TeamStaff(Base):
    __tablename__ = "team_staff"

    id        = Column(Integer, primary_key=True, index=True)
    coach_id  = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    team_id   = Column(Integer, ForeignKey("teams.id"), nullable=False)
    joined_at = Column(DateTime, default=datetime.utcnow)

    coach = relationship("Coach")
    team  = relationship("Team")


class SharedGameHidden(Base):
    """A game shared with me that I took off my own list.

    Only my view: the sender's game is untouched, the same way removing a
    shared player from a roster leaves the owner's roster alone.
    """
    __tablename__ = "shared_game_hidden"

    id       = Column(Integer, primary_key=True, index=True)
    coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=False, index=True)
    game_id  = Column(Integer, ForeignKey("game_sessions.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class QuestionnaireTranslation(Base):
    """The questionnaire in one language, translated once and kept.

    The whole form is about two hundred short strings, and it never changes
    between respondents — so translating it per visitor would be paying for the
    same work every time somebody opened the link. Translated on the first
    request for a language and read from here forever after, keyed by the
    question version so a reworded question is retranslated rather than served
    from a cache of the old one.
    """
    __tablename__ = "questionnaire_translations"

    id         = Column(Integer, primary_key=True, index=True)
    version    = Column(Integer, nullable=False)
    lang       = Column(String, nullable=False, index=True)
    payload    = Column(JSON, nullable=False)   # same shape as GET /questionnaire/form
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("version", "lang", name="uq_questionnaire_lang"),)


class QuestionnaireResponse(Base):
    """One filled-in discovery questionnaire, from someone with no account.

    Answers are stored as INDEXES against a version rather than as the option
    text: the wording is the instrument, and copying it onto every row would
    mean a later edit leaving the stored text and the live question saying
    different things with nothing to say which was answered. The version says
    which list the indexes refer to.
    """
    __tablename__ = "questionnaire_responses"

    id         = Column(Integer, primary_key=True, index=True)
    version    = Column(Integer, nullable=False, default=1)
    role       = Column(String, nullable=False, index=True)
    name       = Column(String, nullable=False)
    # Optional, and asked for one reason: an invite when the app is ready, and
    # a follow-up call. Optional because a required email on a cold public form
    # costs responses, and a response with no address is still evidence.
    email      = Column(String, nullable=True, index=True)
    age_range  = Column(String, nullable=True)
    # {"0": [1, 3], "1": 2, ...} — question index to option index, or a list of
    # them where the question takes more than one.
    answers    = Column(JSON, nullable=False, default=dict)
    # Free text, and usually the most useful thing on the row.
    comment    = Column(Text, nullable=True)
    # For spotting one person filling it in twenty times, and nothing else. A
    # hash, because an IP is personal data and the question it answers here is
    # only "is this the same submitter as that one".
    submitter  = Column(String, nullable=True, index=True)
    source     = Column(String, nullable=True)   # ?from= on the link, for tracking a channel
    created_at = Column(DateTime, default=datetime.utcnow)


class RosterProposal(Base):
    """"I have a player you don't" — waiting on the team to say yes or no.

    When two coaches who each kept the same team join up, most of the roster is
    the same two people written down twice and merges silently. What is left is
    the interesting part: a player one of them has and the other has never seen.
    That is not automatically a new player — it can be a tryout who never made
    it, or last season's roster — so it is offered, not added.
    """
    __tablename__ = "roster_proposals"

    id          = Column(Integer, primary_key=True, index=True)
    team_id     = Column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    # The proposer's own row. Approving moves THIS row onto the team, so the
    # player's history comes with them rather than being retyped.
    player_id   = Column(Integer, ForeignKey("players.id"), nullable=False)
    proposed_by = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    status      = Column(String, nullable=False, default="pending")  # pending/approved/rejected
    decided_by  = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)

    team     = relationship("Team")
    player   = relationship("Player")
    proposer = relationship("Coach", foreign_keys=[proposed_by])


# ── Staff messaging ──────────────────────────────────────────────────────────

class Conversation(Base):
    __tablename__ = "conversations"

    id         = Column(Integer, primary_key=True, index=True)
    is_group   = Column(Boolean, default=False)
    title      = Column(String, nullable=True)      # group name
    created_by = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_at    = Column(DateTime, default=datetime.utcnow)  # sort key


class ConversationMember(Base):
    __tablename__ = "conversation_members"

    id                   = Column(Integer, primary_key=True, index=True)
    conversation_id      = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    coach_id             = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    last_read_message_id = Column(Integer, nullable=True)


class StaffMessage(Base):
    __tablename__ = "staff_messages"

    id              = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    sender_id       = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    text            = Column(Text, nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)
    # The message this one answers. A group conversation moves faster than any
    # one thread in it, and "yes" three messages later is an answer to nothing.
    parent_id       = Column(Integer, ForeignKey("staff_messages.id"), nullable=True)
    edited_at       = Column(DateTime, nullable=True)
    # See PlayerComment.deleted_at — the row stays so replies to it still read.
    deleted_at      = Column(DateTime, nullable=True)

    attachments = relationship("StaffMessageAttachment", cascade="all, delete-orphan")


class StaffMessageAttachment(Base):
    __tablename__ = "staff_message_attachments"

    id           = Column(Integer, primary_key=True, index=True)
    message_id   = Column(Integer, ForeignKey("staff_messages.id"), nullable=False)
    kind         = Column(String, nullable=False)   # report | image | audio
    report_type  = Column(String, nullable=True)
    report_id    = Column(Integer, nullable=True)
    report_title = Column(String, nullable=True)
    report_text  = Column(Text, nullable=True)       # snapshot for reports
    data         = Column(Text, nullable=True)        # base64 data URI for image/audio
    name         = Column(String, nullable=True)


class TeamInvite(Base):
    """Invite a coach (existing account or by email) into a team / sub-team.
    Existing accounts approve/reject; unknown emails get a signup invite."""
    __tablename__ = "team_invites"

    id               = Column(Integer, primary_key=True, index=True)
    team_id          = Column(Integer, ForeignKey("teams.id"), nullable=False)
    invited_by       = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    invited_coach_id = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    invited_email    = Column(String, nullable=True)
    code             = Column(String, nullable=True)   # signup/join code for email invites
    # "invite": the team asked a coach in — that coach approves.
    # "request": a coach asked to join — the team OWNER approves.
    # The row shape is identical; only who may approve it differs, so the two
    # must never be listed in the same inbox.
    kind             = Column(String, default="invite")
    status           = Column(String, default="pending")  # pending / approved / rejected
    created_at       = Column(DateTime, default=datetime.utcnow)


class PasswordReset(Base):
    """One request to set a new password, for a coach or a player.

    The token is stored as a hash, never as itself. A reset token is a
    temporary password: anyone holding one can take the account, so a leaked
    database should not hand over a working set of them. The link carries the
    real token, this row can only recognise it.

    Rows are kept after use rather than deleted, so a token cannot be replayed
    and so a support question about an account has something to read.
    """
    __tablename__ = "password_resets"

    id         = Column(Integer, primary_key=True, index=True)
    audience   = Column(String, nullable=False, index=True)   # "coach" | "player"
    user_id    = Column(Integer, nullable=False, index=True)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at    = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def is_live(self) -> bool:
        return self.used_at is None and self.expires_at > datetime.utcnow()


class EmailPreference(Base):
    """Whether one account wants activity email, and the token that turns it off.

    A separate table rather than columns on coaches/player_users on purpose.
    init_db() creates missing tables on every backend but only adds columns on
    SQLite, so a column added here would work locally and silently not exist on
    the deployed database. A new table needs no migration path to arrive.

    A missing row means opted in — the default has to hold for every account
    that existed before this table did, without backfilling anything.
    """
    __tablename__ = "email_preferences"

    id          = Column(Integer, primary_key=True, index=True)
    # "coach" or "player". The two id spaces are independent, so audience is
    # part of the identity of a row, not a detail of it.
    audience    = Column(String, nullable=False, index=True)
    user_id     = Column(Integer, nullable=False, index=True)
    opted_out   = Column(Boolean, default=False, nullable=False)
    # Unguessable and stable: it goes in the footer of every message, and a
    # link that stops working is a link that traps someone in a mailing list.
    token       = Column(String, unique=True, index=True, nullable=False)
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("audience", "user_id", name="uq_email_pref_audience_user"),
    )


class PendingNotification(Base):
    """A notification waiting to go out in a digest rather than on its own.

    Comments and replies are the events people generate in bursts: a coach and
    a player go back and forth on one training program and that is six emails
    in four minutes about a conversation they are both already having. So those
    events queue here and leave as one message per hour instead.

    Everything else still sends immediately. The distinction is not importance
    but frequency: a report being shared happens once and is worth an
    interruption; the eighth reply in a thread is not.

    A row is claimed by stamping sent_at before the message is built, so two
    processes flushing at the same time cannot both send it. A new table rather
    than columns anywhere, for the reason written on EmailPreference above.
    """
    __tablename__ = "pending_notifications"

    id         = Column(Integer, primary_key=True, index=True)
    audience   = Column(String, nullable=False, index=True)
    user_id    = Column(Integer, nullable=False, index=True)
    # The same i18n key and params the in-app row carries, so the digest says
    # what the app says.
    i18n_key   = Column(String, nullable=False)
    params     = Column(JSON, nullable=True)
    link       = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # Set when the row has been folded into a message that went out, or when it
    # was claimed by a flush that then failed. Either way it is not sent twice.
    sent_at    = Column(DateTime, nullable=True, index=True)


class DecisionToken(Base):
    """One approve-or-decline link, sent in an email.

    The request it answers already exists — a consent request, a join request,
    an invite, a roster proposal. This is only a way to answer it without
    opening the app, so it carries no decision of its own: which way it goes is
    chosen when the link is followed, not when it is minted. One token per
    request per person, and it answers only that one.

    Stored as a hash, like a password reset, so a leaked database hands over no
    working links. Anyone holding the link can answer as that person, which is
    exactly what it is for, and why it expires.
    """
    __tablename__ = "decision_tokens"

    id         = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String, unique=True, index=True, nullable=False)
    # Which kind of request, which row of it, and who is entitled to answer.
    kind       = Column(String, nullable=False)
    target_id  = Column(Integer, nullable=False)
    audience   = Column(String, nullable=False)
    user_id    = Column(Integer, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    # Stamped when the link has been followed through to a decision. A request
    # answered inside the app instead leaves this null, and the link then finds
    # the request already settled and says so.
    used_at    = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def is_live(self) -> bool:
        return self.used_at is None and datetime.utcnow() < self.expires_at


class AccountDeletion(Base):
    """A record that somebody asked for their account to be closed.

    A row rather than only a flag, because three different questions need
    answering later and a boolean answers none of them: when was it asked for,
    has it been undone, and has the personal data actually been cleared yet.

    TWO PHASES, ON PURPOSE

    Asking closes the account at once — signed out everywhere, cannot sign in,
    invisible to everyone else. Nothing personal is destroyed yet, so the whole
    of it can be undone from a link in the confirmation email for as long as the
    window lasts. Only when the window passes is the name, address and the rest
    overwritten, and that part cannot be undone by anyone.

    The alternative, scrubbing immediately, makes "undo" a word that means
    nothing: the account would come back with no name and no way to sign in.
    """
    __tablename__ = "account_deletions"

    id           = Column(Integer, primary_key=True, index=True)
    audience     = Column(String, nullable=False, index=True)
    user_id      = Column(Integer, nullable=False, index=True)
    # Hashed, like every other emailed token here: a leaked table hands over no
    # working links.
    token_hash   = Column(String, unique=True, index=True, nullable=False)
    requested_at = Column(DateTime, default=datetime.utcnow, index=True)
    undone_at    = Column(DateTime, nullable=True)
    # When the personal data was actually overwritten. Past this there is
    # nothing left to restore and the row is only a record that it happened.
    purged_at    = Column(DateTime, nullable=True, index=True)


class EmailSend(Base):
    """One attempt to put a message in somebody's inbox, and how it went.

    Two questions this exists to answer, neither of which the logs could:
    "did that email actually go out?", and "it did not, so send it again."

    Every send was fire-and-forget by design — mail must never be able to break
    the event that caused it — which is right, and which also meant a provider
    having a bad thirty seconds lost a message permanently and silently.

    The rendered message is stored rather than the ingredients. A retry then
    sends the very bytes that failed, instead of re-rendering from a world that
    has moved on: a comment edited, a name changed, a report un-shared. It also
    means a retry cannot fail for a new reason.
    """
    __tablename__ = "email_sends"

    id              = Column(Integer, primary_key=True, index=True)
    to_address      = Column(String, nullable=False, index=True)
    subject         = Column(String, nullable=False)
    body            = Column(Text, nullable=False)
    html            = Column(Text, nullable=True)
    reply_to        = Column(String, nullable=True)
    # Who it was for, where there is a who. A digest and a notification have
    # one; nothing stops a future sender from having none.
    audience        = Column(String, nullable=True, index=True)
    user_id         = Column(Integer, nullable=True, index=True)
    # What produced it: "event:signup_coach", "notif:reportShared", "digest".
    # Enough to answer "are the welcome emails going out?" without reading
    # anybody's mail.
    kind            = Column(String, nullable=True, index=True)
    # sent | failed | abandoned
    status          = Column(String, nullable=False, default="failed", index=True)
    attempts        = Column(Integer, nullable=False, default=0)
    last_error      = Column(Text, nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow, index=True)
    sent_at         = Column(DateTime, nullable=True)
    # When to try again. Stamped forward before each attempt so two processes
    # cannot both be retrying the same message.
    next_attempt_at = Column(DateTime, nullable=True, index=True)


class TeamJoinLink(Base):
    """A standing signup link for a team.

    One per coach per team, not one per team: a link belongs to whoever made
    it, so revoking yours cannot silently kill an assistant's. Anyone who
    already joined stays — revoking closes the door, it does not undo who is
    already inside.
    """
    __tablename__ = "team_join_links"

    id         = Column(Integer, primary_key=True, index=True)
    team_id    = Column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("coaches.id"), nullable=False)
    code       = Column(String, nullable=False, unique=True, index=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    team    = relationship("Team")
    creator = relationship("Coach")
    joins   = relationship("TeamJoinEvent", back_populates="link", cascade="all, delete-orphan")

    @property
    def is_live(self) -> bool:
        return self.revoked_at is None


class TeamJoinEvent(Base):
    """Who came in through a link — so the coach who shared it can see."""
    __tablename__ = "team_join_events"

    id             = Column(Integer, primary_key=True, index=True)
    link_id        = Column(Integer, ForeignKey("team_join_links.id"), nullable=False, index=True)
    coach_id       = Column(Integer, ForeignKey("coaches.id"), nullable=True)       # staff
    player_user_id = Column(Integer, ForeignKey("player_users.id"), nullable=True)  # player
    player_id      = Column(Integer, ForeignKey("players.id"), nullable=True)       # roster entry
    display_name   = Column(String, nullable=True)
    kind           = Column(String, nullable=False)   # "staff" | "player"
    created_at     = Column(DateTime, default=datetime.utcnow)

    link = relationship("TeamJoinLink", back_populates="joins")


class PlayerAccess(Base):
    """A coach who can see a player they do not own.

    Sharing a report about someone hands the person over with it — otherwise
    the recipient reads an evaluation of a player they cannot look up. It is
    the SAME player record, not a copy: one history, and each coach keeps their
    own BIM grade because that is scoped per coach elsewhere.
    """
    __tablename__ = "player_access"

    id         = Column(Integer, primary_key=True, index=True)
    player_id  = Column(Integer, ForeignKey("players.id"), nullable=False, index=True)
    coach_id   = Column(Integer, ForeignKey("coaches.id"), nullable=False, index=True)
    granted_by = Column(Integer, ForeignKey("coaches.id"), nullable=True)
    source     = Column(String, nullable=True)   # "shared_report" | "join_link"
    created_at = Column(DateTime, default=datetime.utcnow)

    player = relationship("Player")

