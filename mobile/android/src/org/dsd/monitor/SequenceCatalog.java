package org.dsd.monitor;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

/** Display-only next-sequence descriptions supplied by the current source. */
public final class SequenceCatalog {
    private static final SequenceCatalog EMPTY = new SequenceCatalog("", new String[0][]);
    private final String revision;
    private final String[][] entries;

    private SequenceCatalog(String revision, String[][] entries) {
        this.revision = revision;
        this.entries = entries;
    }

    public static SequenceCatalog empty() {
        return EMPTY;
    }

    /** Reads and closes the example packaged with the app. */
    public static SequenceCatalog demo(InputStream stream) throws IOException, JSONException {
        StringBuilder text = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                text.append(line).append('\n');
            }
        }
        return fromState(new JSONObject(text.toString()));
    }

    /** Missing or ambiguous catalogs provide no selectable entries. */
    public static SequenceCatalog fromState(JSONObject state) {
        JSONArray candidates = state == null ? null : state.optJSONArray("next_sequences");
        if (candidates == null || candidates.length() == 0) {
            return EMPTY;
        }
        Set<String> ids = new HashSet<>();
        String[][] values = new String[candidates.length()][];
        for (int i = 0; i < values.length; i++) {
            JSONObject candidate = candidates.optJSONObject(i);
            if (candidate == null) {
                return EMPTY;
            }
            String id = text(candidate, "id");
            String label = text(candidate, "label");
            String description = text(candidate, "description");
            if (id.isEmpty() || label.isEmpty() || !ids.add(id)) {
                return EMPTY;
            }
            values[i] = new String[]{id, label, description};
        }
        return new SequenceCatalog(text(state, "next_sequences_revision"), values);
    }

    private static String text(JSONObject object, String key) {
        Object value = object.opt(key);
        return value instanceof String ? ((String) value).trim() : "";
    }

    public int size() {
        return entries.length;
    }

    public String id(int index) {
        return entries[index][0];
    }

    public String label(int index) {
        return entries[index][1];
    }

    public String description(int index) {
        return entries[index][2];
    }

    public boolean sameAs(SequenceCatalog other) {
        return other != null && revision.equals(other.revision) && Arrays.deepEquals(entries, other.entries);
    }
}
