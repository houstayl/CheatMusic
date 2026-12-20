import copy


class Region:
    def __init__(self, topleft, bottomright, clef):
        self.topleft = topleft
        self.bottomright = bottomright
        self.clef = clef
        self.notes = []
        self.accidentals = []
        self.staff_line_groups = []

    def __setstate__(self, state):
        """Drop legacy 'implied_lines' when unpickling older .pkl files."""
        state.pop("implied_lines", None)
        self.__dict__.update(state)

    def is_point_in_region(self, point):
        if self.topleft[0] < point[0] < self.bottomright[0] and self.topleft[1] < point[1] < self.bottomright[1]:
            return True
        return False

    def copy(self):
        return copy.copy(self)

    def find_accidental_for_note(self, overwrite, note_height):
        for note in self.notes:
            if note.accidental != "" and overwrite == False:
                continue
            closest = 0
            for acc in self.accidentals:
                if (
                    acc.letter.lower() == note.letter.lower()
                    and acc.center[0] < note.center[0]
                    and abs(acc.center[1] - note.center[1]) < 2 * note_height
                ):
                    if type(closest) == int:
                        closest = acc
                    elif acc.center[0] > closest.center[0]:
                        closest = acc
            if type(closest) != int:
                if closest.letter.lower() == note.letter.lower() and (note.accidental.islower() or note.accidental == ""):
                    note.accidental = closest.type
            else:
                note.accidental = ""

    def __str__(self):
        topleft_string = "(" + str(self.topleft[0]) + ", " + str(self.topleft[1]) + ")"
        bottomright_string = "(" + str(self.bottomright[0]) + ", " + str(self.bottomright[1]) + ")"
        return (
            "Top left: " + topleft_string
            + " Bottom right: " + bottomright_string
            + " Clef: " + str(self.clef)
            + " Num notes: " + str(len(self.notes))
            + " Num accidentals: " + str(len(self.accidentals))
        )
