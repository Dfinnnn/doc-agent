-- The draft as first proposed, kept when a refine (or leaving out a suggestion)
-- replaces the proposal (Part 23). Set once, never overwritten; NULL if never changed.

ALTER TABLE operations ADD COLUMN first_proposal TEXT;
