from FeatureObject import Feature
class Note(Feature):

    def __init__(self, topleft, bottomright, note_type="quarter", auto_extended=False, is_on_line=None, *, is_half_note=None):
        super().__init__(topleft, bottomright, "note")
        self.note_type = is_half_note if is_half_note is not None else note_type
        self.auto_extended = auto_extended
        #is on line or is on bar
        self.is_on_line = is_on_line

    @property
    def is_half_note(self):
        """Backwards-compatible alias for note_type."""
        return self.note_type

    @is_half_note.setter
    def is_half_note(self, value):
        self.note_type = value

    def __setstate__(self, state):
        """Migrate legacy pickled Notes that stored 'is_half_note' instead of 'note_type'."""
        if "note_type" not in state and "is_half_note" in state:
            state["note_type"] = state.pop("is_half_note")
        self.__dict__.update(state)

    def is_auto_extended(self):
        return self.auto_extended

    def __str__(self):
        topleft_string = "(" + str(self.topleft[0]) + ", " + str(self.topleft[1]) + ")"
        bottomright_string = "(" + str(self.bottomright[0]) + ", " + str(self.bottomright[1]) + ")"
        return "Top left: " + topleft_string + " Bottom right: " + bottomright_string + "Type: " + str(self.type) + ", note_type: " + str(self.note_type) + ", is_on_line:" + str(self.is_on_line)



