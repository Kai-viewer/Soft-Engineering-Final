-- Soft-Engineering-Final PostgreSQL schema
-- Generated from the current SQLAlchemy models.
-- For a new, empty database only. This file creates schema objects; it does not seed application data.
-- For an existing Render/Neon database, use the project's Alembic migrations instead.

BEGIN;

CREATE TABLE borrow_methods (
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(50) NOT NULL, 
	description TEXT NOT NULL, 
	url VARCHAR(255), 
	sort_order SMALLINT DEFAULT '0' NOT NULL, 
	PRIMARY KEY (code)
);

CREATE TABLE equipment (
	id SERIAL NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	total_quantity INTEGER DEFAULT '25' NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE floor_plans (
	id SERIAL NOT NULL, 
	building VARCHAR(20) NOT NULL, 
	floor INTEGER NOT NULL, 
	image_path VARCHAR(255) NOT NULL, 
	width INTEGER NOT NULL, 
	height INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_floor_plans_building_floor UNIQUE (building, floor)
);

CREATE TABLE rooms (
	id SERIAL NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	floor INTEGER NOT NULL, 
	capacity INTEGER NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	panorama_path VARCHAR(255), 
	floor_plan_path VARCHAR(255), 
	map_x FLOAT, 
	map_y FLOAT, 
	active BOOLEAN DEFAULT true NOT NULL, 
	building VARCHAR(20) DEFAULT '管理學院' NOT NULL, 
	room_type VARCHAR(50), 
	alias VARCHAR(50), 
	category VARCHAR(20) DEFAULT 'classroom' NOT NULL, 
	bookable BOOLEAN DEFAULT true NOT NULL, 
	manager VARCHAR(100), 
	borrow_method VARCHAR(30), 
	location VARCHAR(100), 
	usage_note TEXT, 
	note TEXT, 
	source_url VARCHAR(255), 
	PRIMARY KEY (id), 
	CONSTRAINT ck_rooms_capacity CHECK (capacity > 0), 
	CONSTRAINT ck_rooms_map_coordinates CHECK ((map_x IS NULL AND map_y IS NULL) OR (map_x IS NOT NULL AND map_y IS NOT NULL AND map_x BETWEEN 0 AND 100 AND map_y BETWEEN 0 AND 100)), 
	UNIQUE (code)
);

CREATE TABLE users (
	id SERIAL NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	display_name VARCHAR(100) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(16) DEFAULT 'member' NOT NULL, 
	status VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_users_role CHECK (role IN ('member', 'teacher', 'admin')), 
	CONSTRAINT ck_users_status CHECK (status IN ('pending', 'approved', 'rejected')), 
	UNIQUE (email)
);

CREATE TABLE bookings (
	id SERIAL NOT NULL, 
	room_id INTEGER NOT NULL, 
	requester_id INTEGER NOT NULL, 
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	purpose TEXT DEFAULT '' NOT NULL, 
	review_note TEXT, 
	return_note TEXT, 
	reviewed_by_id INTEGER, 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	checked_out_at TIMESTAMP WITH TIME ZONE, 
	returned_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_bookings_interval CHECK (ends_at > starts_at), 
	CONSTRAINT ck_bookings_status CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'checked_out', 'returned')), 
	FOREIGN KEY(room_id) REFERENCES rooms (id), 
	FOREIGN KEY(requester_id) REFERENCES users (id), 
	FOREIGN KEY(reviewed_by_id) REFERENCES users (id)
);

CREATE TABLE courses (
	id SERIAL NOT NULL, 
	title VARCHAR(150) NOT NULL, 
	teacher_id INTEGER NOT NULL, 
	room_id INTEGER NOT NULL, 
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(16) DEFAULT 'requested' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_courses_interval CHECK (ends_at > starts_at), 
	CONSTRAINT ck_courses_status CHECK (status IN ('requested', 'confirmed')), 
	FOREIGN KEY(teacher_id) REFERENCES users (id), 
	FOREIGN KEY(room_id) REFERENCES rooms (id)
);

CREATE TABLE room_facilities (
	id SERIAL NOT NULL, 
	room_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	quantity INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_room_facilities_room_name UNIQUE (room_id, name), 
	FOREIGN KEY(room_id) REFERENCES rooms (id) ON DELETE CASCADE
);

CREATE TABLE sessions (
	token_hash VARCHAR(64) NOT NULL, 
	user_id INTEGER NOT NULL, 
	csrf_token VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (token_hash), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE booking_items (
	booking_id INTEGER NOT NULL, 
	equipment_id INTEGER NOT NULL, 
	quantity INTEGER DEFAULT '1' NOT NULL, 
	PRIMARY KEY (booking_id, equipment_id), 
	FOREIGN KEY(booking_id) REFERENCES bookings (id) ON DELETE CASCADE, 
	FOREIGN KEY(equipment_id) REFERENCES equipment (id)
);

CREATE INDEX ix_bookings_requester_id ON bookings (requester_id);

CREATE INDEX ix_bookings_room_starts ON bookings (room_id, starts_at);

CREATE INDEX ix_courses_room_starts ON courses (room_id, starts_at);

CREATE INDEX ix_courses_teacher_id ON courses (teacher_id);

CREATE INDEX ix_room_facilities_room_id ON room_facilities (room_id);

CREATE INDEX ix_sessions_expires_at ON sessions (expires_at);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

COMMIT;

