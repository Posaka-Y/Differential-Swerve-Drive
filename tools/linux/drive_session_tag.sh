# Expected drive build for Central V2 sessions. Checked against all three HELLOs.
expected_drive_tag() {
    local tag=${1-${DRIVE_TAG-73b11c18}}
    if [[ ! $tag =~ ^[0-9a-fA-F]{8}$ ]]; then
        echo "Expected drive firmware tag must be eight hexadecimal digits" >&2
        return 2
    fi
    printf '%s\n' "${tag,,}"
}
