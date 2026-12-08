from azlex_tools.people import joint_committees as J


def test_a_jlbc_page_lists_its_members_and_chairmen():
    page = (
        "In 1979, a bill was passed to expand and alter the committee membership, which now consists of the following "
        "16 members: Representative John Kavanagh Chairman 2011 Senator Don Shooter Chairman 2012 Representative Lela "
        "Alston Senator Andy Biggs Representative Olivia Cajero Bedford Senator Sine Kerr Vacant The primary powers and "
        "duties of the JLBC relate to ascertaining facts"
    )
    assert J.members(page) == [
        ("chair", "John Kavanagh"),
        ("chair", "Don Shooter"),
        ("member", "Lela Alston"),
        ("member", "Andy Biggs"),
        ("member", "Olivia Cajero Bedford"),
        ("member", "Sine Kerr"),
    ]
    assert J.session_of("20121204125115") == "50th-legislature-2nd-regular-session"
    assert J.session_of("20250301000000") == "57th-legislature-1st-regular-session"
