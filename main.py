import argparse
import csv
from datetime import datetime, timedelta
from dateutil.easter import easter, EASTER_ORTHODOX, EASTER_WESTERN
import logging
import os
import sys

import dateparser
from fpdf import FPDF

# Suppress benign warnings
logging.getLogger('fontTools.subset').level = logging.ERROR


def get_important_dates(
    date_file,
    start_year,
    end_year
):
    """Process important dates from dates.csv

    Args:
        date_file (str): Path to 'dates.csv'
        start_year (int): Start year for the date range.
        end_year (int): End year for the date range.

    Returns:
        Dictionary with 'yyyy-mm-dd' keys and (long description,
        short description) tuple values for all dates in the range.
    """
    # Unpack the rows from the date file.
    date_rows = []
    if os.path.exists(date_file):
        with open(date_file, 'r') as f:
            reader = csv.reader(f, delimiter=',')
            for row in reader:
                # Make sure we get valid data in the rows.
                if not any([i.isdigit() for i in row]):
                    continue

                r = [*row, *[None] * (7 - len(row))]
                date_rows.append(r)

    # Define important dates based on the date rows.
    # Actual dates of non-fixed important dates (such as 2nd Sunday
    # in May for Mother's Day, etc) will be determined here.
    important_dates = {}
    for row in date_rows:
        for year in range(start_year, end_year + 1):
            month, day, week_num, week_day, pos = row[:5]
            # Can be positive or negative
            pos = pos and int(pos)

            key = None
            # Special case for Easter due to the complex nature this
            # holiday is calculated. Only use the internal easter()
            # function if month or day (etc) have not been provided in
            # dates.csv to respect explicit setting of this date.
            if row[5].lower().strip() == 'easter' and not any([
                month,
                day,
            ]):
                method_constants = {
                    1: EASTER_ORTHODOX,
                    2: EASTER_WESTERN,
                }
                method = method_constants.get(pos, EASTER_WESTERN)
                key = easter(year, method=method).strftime('%Y-%m-%d')
            elif not month:
                continue
            elif day:
                key = '-'.join([
                    str(year).zfill(4),
                    month.zfill(2),
                    day.zfill(2),
                ])
            # Positive positions (e.g. 2nd Sunday of May)
            elif week_day and isinstance(pos, int) and pos > 0:
                week_day = week_day.lower()

                start = datetime(year=year, month=int(month), day=1)
                if int(month) < 12:
                    end = datetime(year=year, month=int(month) + 1, day=1)
                else:
                    # Next month is next year. Roll over.
                    end = datetime(year=year + 1, month=1, day=1)

                for i in range((end - start).days):
                    date = start + timedelta(days=i - 1)

                    if not pos:
                        break
                    elif date.strftime('%A').lower() == week_day:
                        key = date.strftime('%Y-%m-%d')
                        pos -= 1
            # Negative positions (e.g. Last Monday of May)
            elif week_day and isinstance(pos, int) and pos < 0:
                week_day = week_day.lower()

                start = datetime(year=year, month=int(month), day=1)
                if int(month) < 12:
                    end = datetime(year=year, month=int(month) + 1, day=1)
                else:
                    # Next month is next year. Roll over.
                    end = datetime(year=year + 1, month=1, day=1)

                for i in range((end - start).days):
                    date = end - timedelta(days=i + 1)

                    if not pos:
                        break
                    elif date.strftime('%A').lower() == week_day:
                        key = date.strftime('%Y-%m-%d')
                        pos += 1

            if not key:
                continue
            elif not important_dates.get(key):
                important_dates[key] = []
            important_dates[key].append((row[5], row[6]))

    return important_dates


def get_version(script_dir):
    """Get the version

    Args:
        script_dir: Root directory of entrypoint code
    """
    version_file = os.path.join(script_dir, 'version.txt')
    data = {}

    if os.path.isfile(version_file):
        with open(version_file, 'r', encoding='utf-8') as f:
            for line in f:
                k, sep, v = line.partition('=')
                if not sep:
                    continue
                data[k.strip()] = v.strip()

        python_version = data['python'].split()[-1]
        pyinstaller_version = data['pyinstaller']
        built = data['built']
        branch = data['branch']
        version = data['version']

        dt_utc = datetime.fromisoformat(built.replace("Z", "+00:00"))
        dt_local = dt_utc.astimezone()

        built = dt_local.strftime('%b %d %Y, %X')

        version_str = (
            f'{version} ({branch}, {built}) '
            f'[Python {python_version}, PyInstaller {pyinstaller_version}]'
        )
    else:
        version_str = ''

    return version_str


def main(
    date_start: str,
    date_end: str,
    hour_interval: int,
    save_path: str,
    week_start: str = 'monday',
    toolbar_pos="left",
    date_file=None,
) -> None:
    if toolbar_pos.lower() == 'right':
        toolbar = -5
        toolbar_links = (210 - 12, 15.624 - 5.5 / 2)
    else:
        toolbar = 5
        toolbar_links = (12, 15.624 - 5.5 / 2)

    # Text color (90% gray)
    color_text = (26, 26, 26)
    # Text color (50% gray)
    color_text_light = (
        color_text[0] + 127,
        color_text[1] + 127,
        color_text[2] + 127,
    )
    # Bg color for weekend shading (10% gray)
    color_weekend_bg = (230, 230, 230)
    # Lighter color for grid ruling lines (30% gray)
    color_ruling = (179, 179, 179)
    # Page background (white)
    color_page_bg = (255, 255, 255)
    color_event_bg = (205, 205, 205)

    # x, y for top right corner of grid
    grid_start = (8.002, 22.625)

    # x, y for separator line in header
    daily_header_sep = (toolbar + 30.002, 6.808)
    # x, y for daily day number (e.g. 31)
    daily_day_num = (toolbar + 19.002, 4.486)
    # x, y for daily day name (e.g. Monday)
    daily_day_name = (daily_header_sep[0] + 3, 6.916)
    # x, y for daily month name (e.g. June)
    daily_month_name = (daily_header_sep[0] + 3, 14.343)
    # x, y for daily hour rulings (e.g. 01-23)
    daily_hour_num = (toolbar + 13.502, 15.624)
    # input((((grid_start[1] - 15.624) / 14) * 12))
    # x, y for event description.
    daily_day_event = (
        toolbar + grid_start[0] + (5.5 * 3.5),
        grid_start[1] + 5.5 - 1.8
    )

    # x, y for separator line in header
    monthly_header_sep = (toolbar + 35.714, 6.808)
    # x, y for monthly month name (e.g. June)
    monthly_month_name = (monthly_header_sep[0] + 4, 4.486)
    # x, y for monthly month number (e.g. 06)
    monthly_month_num = (monthly_header_sep[0] - 3, 6.916)
    # x, y for year (e.g. 2024)
    monthly_year = (monthly_header_sep[0] - 3, 14.343)
    # x, y for monthly day number (e.g. 31)
    monthly_day_num = (toolbar + grid_start[0] + 3, grid_start[1] + 3)
    monthly_day_event = (toolbar + grid_start[0], grid_start[1] + 8)

    # yearly_year = (grid_start[0], 4.486)
    # yearly_month_name = (toolbar + grid_start[0], grid_start[1] + 3)

    # Dumb fix for text y position not matching my Inkscape draft
    # exactly. Need to correct the render position by a fixed value from
    # guess-and-check. This is probably a quirk with Inkscape and doesn't
    # need to be NASA-precise anyway but accuracy helps when designing.
    fix_font_y_pos = {
        42: 1.1,
        22: -1.2,
        16: -1,
        14: -1,
        10: +.32,
        12: +0.3,
        8: +.25,
    }

    week = [
        'monday',
        'tuesday',
        'wednesday',
        'thursday',
        'friday',
        'saturday',
        'sunday',
    ]
    week_start = week_start.lower()
    # Reorder based on preferred start of the week.
    week = [*week[week.index(week_start):], *week[:week.index(week_start)]]
    date_days = (date_end - date_start).days
    script_path = os.path.realpath(__file__)

    # Font
    font_file = os.path.join(
        os.path.dirname(script_path),
        'res',
        'GentiumPlus-6.200',
        'GentiumPlus-Regular.ttf'
    )
    font_family = 'Gentium Plus'
    font_style = ''

    pdf = FPDF('P', 'mm', 'A4')
    pdf.add_font(family=font_family, style=font_style, fname=font_file)
    pdf.set_font(font_family, font_style, 42)

    important_dates = get_important_dates(
        date_file,
        date_start.year,
        date_end.year,
    )
    # eg: {'2024-10-27' : {'monthly': month_link, 'daily': day_link}}
    date_links = {}
    section_start = {}

    # TODO: Year view is pointless but will leave here
    #   in case I change my mind.
    # ##################################################################
    # # Init yearly view
    # ##################################################################
    # last_year = None
    # for i in range(date_days):
    #     date = date_start + timedelta(days=i)
    #     year = date.strftime('%Y')
    #     if not last_year == year:
    #         last_year = year
    #         pdf.add_page()

    #         link_id = pdf.add_link()
    #         pdf.set_link(link_id)

    #         if not section_start.get('yearly'):
    #             section_start['yearly'] = pdf.page

    #         # Year name
    #         pdf.set_font_size(42)
    #         pdf.set_text_color(color_text)

    #         text = year
    #         width = pdf.get_string_width(text)

    #         x, y = yearly_year
    #         pdf.set_xy(
    #             x + toolbar + (((210 - 2 * x) / 6) - width) / 2,
    #             y + fix_font_y_pos[42]
    #         )
    #         pdf.cell(width, text=text, align='C')

    #         # Vertical grid lines
    #         x, y = grid_start
    #         x_off = x + toolbar + ((210 - 2 * x) / 6)
    #         y_off = x + x_off / 7 * 5

    #         for n in range(7):
    #             x, y = yearly_month_name
    #             text = year
    #             pdf.set_xy(
    #                 x + x_off * n,
    #                 y + fix_font_y_pos[14]
    #             )

    #         for n in range(43):
    #             if n % 7:
    #                 pdf.set_draw_color(color_ruling)
    #                 pdf.set_line_width(0.25)
    #             else:
    #                 # TODO: Remove
    #                 pdf.set_draw_color(color_text)
    #                 pdf.set_line_width(0.5)

    #             pdf.line(
    #                 x + ((210 - 2 * x) / (7 * 6)) * n + toolbar,
    #                 y,
    #                 x + ((210 - 2 * x) / (7 * 6)) * n + toolbar,
    #                 149.125,
    #             )
    #     date_links[date.strftime('%F')] = {'date': date}
    #     date_links[date.strftime('%F')].update({'yearly': link_id})


    ##################################################################
    # Init monthly view
    ##################################################################
    month_list = []
    last_month = None
    for i in range(date_days):
        date = date_start + timedelta(days=i)
        month = date.strftime('%B')
        if not last_month == month:
            month_list.append(date)
            # New month, make page.
            pdf.add_page()

            if not section_start.get('monthly'):
                section_start['monthly'] = pdf.page

            link_id = pdf.add_link()
            pdf.set_link(link_id)
            last_month = month

            # Separator line
            pdf.set_draw_color(color_text)
            pdf.set_line_width(0.5)

            x, y = monthly_header_sep
            # 13mm long
            pdf.line(
                x,
                y,
                x,
                y + 13,
            )

            # Month name
            pdf.set_font_size(42)
            pdf.set_text_color(color_text)

            text = date.strftime('%B')
            width = pdf.get_string_width(text)

            x, y = monthly_month_name
            pdf.set_xy(x, y + fix_font_y_pos[42])
            pdf.cell(width, text=text, align='C')

            # Month number
            pdf.set_font_size(22)
            pdf.set_text_color(color_text)

            text = date.strftime('%m')
            width = pdf.get_string_width(text)

            x, y = monthly_month_num
            pdf.set_xy(x - width, y + fix_font_y_pos[22])
            pdf.cell(width, text=text, align='C')

            # Year
            pdf.set_font_size(16)
            pdf.set_text_color(color_text)

            text = date.strftime('%Y')
            width = pdf.get_string_width(text)

            # link = date_links[date.strftime('%F')]['yearly']

            x, y = monthly_year
            pdf.set_xy(x - width, y + fix_font_y_pos[16])
            pdf.cell(width, text=text, align='C')

            # Weekend shading
            x, y = grid_start
            pdf.set_xy(x + ((210 - 2 * x) / 7) * 5 + toolbar, y)
            pdf.set_fill_color(color_weekend_bg)

            pdf.rect(
                x + ((210 - 2 * x) / 7) * week.index('saturday') + toolbar, y,
                ((210 - 2 * x) / 7) * 1, 149.125 - y,
                style='F'
            )
            pdf.rect(
                x + ((210 - 2 * x) / 7) * week.index('sunday') + toolbar, y,
                ((210 - 2 * x) / 7) * 1, 149.125 - y,
                style='F'
            )

        date_links[date.strftime('%F')] = {'date': date}
        date_links[date.strftime('%F')].update({'monthly': link_id})

    ##################################################################
    # Init daily view
    ##################################################################
    for i in range(date_days):
        if i % 2 == 0:
            pdf.add_page()
            link_id = pdf.add_link()
            pdf.set_link(link_id)
            x_off = 0
        else:
            x_off = 100.497

        if not section_start.get('daily'):
            section_start['daily'] = pdf.page

        # Month day
        pdf.set_font_size(42)
        pdf.set_text_color(color_text)

        date = date_start + timedelta(days=i)
        text = date.strftime('%d')
        width = pdf.get_string_width(text)

        date_links[date.strftime('%F')].update({'daily': link_id})

        x, y = daily_day_num
        pdf.set_xy((x + x_off) - (width / 2), y + fix_font_y_pos[42])
        pdf.cell(width, text=text, align='C')

        # Week name
        pdf.set_font_size(22)
        pdf.set_text_color(color_text)

        text = date.strftime('%A').upper()
        width = pdf.get_string_width(text)

        x, y = daily_day_name
        pdf.set_xy((x + x_off), y + fix_font_y_pos[22])
        pdf.cell(width, text=text, align='C')

        # Month name
        pdf.set_font_size(16)
        pdf.set_text_color(color_text)

        text = date.strftime('%B')
        width = pdf.get_string_width(text)

        link = date_links[date.strftime('%F')]['monthly']

        x, y = daily_month_name
        pdf.set_xy((x + x_off), y + fix_font_y_pos[16])
        pdf.cell(width, text=text, align='C', link=link)

        # Separator line
        pdf.set_draw_color(color_text)
        pdf.set_line_width(0.5)

        x, y = daily_header_sep
        # 13mm long
        pdf.line(
            x + x_off,
            y,
            x + x_off,
            y + 13,
        )

        # Grid
        pdf.set_draw_color(color_ruling)
        pdf.set_line_width(0.25)

        # Horizontal grid lines
        x, y = grid_start
        for n in range(24):
            pdf.line(
                x + x_off + toolbar,
                y + 5.5 * n,
                x + 5.5 * 17 + x_off + toolbar,
                y + 5.5 * n,
            )
        # Vertical grid lines
        for n in range(18):
            if n == 2:
                # Make the third line bold for styling.
                pdf.set_draw_color(color_text)
                pdf.set_line_width(0.5)
                pdf.line(
                    x + 5.5 * n + x_off + toolbar,
                    y + (0.5 / 2) - (0.25 / 2),
                    x + 5.5 * n + x_off + toolbar,
                    y + 5.5 * 23 - ((0.5 / 2) - (0.25 / 2)),
                )
            else:
                pdf.set_draw_color(color_ruling)
                pdf.set_line_width(0.25)
                pdf.line(
                    x + 5.5 * n + x_off + toolbar,
                    y,
                    x + 5.5 * n + x_off + toolbar,
                    y + 5.5 * 23,
                )

        # Hour labels
        x, y = daily_hour_num
        pdf.set_font_size(14)
        # Fill the hour cell and add a border to cover the ruling lines.
        pdf.set_line_width(1)
        pdf.set_draw_color(color_page_bg)
        pdf.set_fill_color(color_page_bg)
        pdf.set_text_color(color_text)
        for n in list(range(0, 24, hour_interval))[1:]:
            text = str(n)
            width = pdf.get_string_width(text)

            pdf.set_xy(
                (x + x_off) - (width / 2),
                y + (5.5 * n) + fix_font_y_pos[14]
            )
            pdf.cell(width, text=text, align='C', fill=True, border=1)

        # Add event description.
        event = date.strftime('%Y-%m-%d')
        event_list = important_dates.get(event, [])
        x, y = daily_day_event
        # pdf.set_font_size(12)

        for event in event_list:
            text = event[1] or event[0]
            width = pdf.get_string_width(text)

            pdf.set_xy(
                x + x_off,
                y + fix_font_y_pos[14]
            )

            if text:
                pdf.cell(width, text=text, align='C', fill=True, border=0.5)
                y += 5.5

    ##################################################################
    # Init habit tracker
    ##################################################################
    for date in month_list:
        # New month, make page.
        pdf.add_page()
        if not section_start.get('habit'):
            section_start['habit'] = pdf.page

        link_id = pdf.add_link()
        pdf.set_link(link_id)

        month_days = []
        d = date
        while d.month == date.month:
            month_days.append(d)
            date_links[d.strftime('%F')].update({'habit': link_id})
            d = d + timedelta(days=1)

        # Separator line
        pdf.set_draw_color(color_text)
        pdf.set_line_width(0.5)

        x, y = monthly_header_sep
        # 13mm long
        pdf.line(
            x,
            y,
            x,
            y + 13,
        )

        # Month name
        pdf.set_font_size(42)
        pdf.set_text_color(color_text)

        link = date_links[date.strftime('%F')]['monthly']
        text = date.strftime('%B')
        width = pdf.get_string_width(text)

        x, y = monthly_month_name
        pdf.set_xy(x, y + fix_font_y_pos[42])
        pdf.cell(width, text=text, align='C', link=link)

        # Month number
        pdf.set_font_size(22)
        pdf.set_text_color(color_text)

        text = date.strftime('%m')
        width = pdf.get_string_width(text)

        x, y = monthly_month_num
        pdf.set_xy(x - width, y + fix_font_y_pos[22])
        pdf.cell(width, text=text, align='C')

        # Year
        pdf.set_font_size(16)
        pdf.set_text_color(color_text)

        text = date.strftime('%Y')
        width = pdf.get_string_width(text)

        # link = date_links[date.strftime('%F')]['yearly']

        x, y = monthly_year
        pdf.set_xy(x - width, y + fix_font_y_pos[16])
        pdf.cell(width, text=text, align='C')

        # Grid
        pdf.set_draw_color(color_ruling)
        pdf.set_line_width(0.25)
        pdf.set_fill_color(color_weekend_bg)

        # Horizontal grid lines
        x, y = grid_start
        pdf.set_line_width(0.25)
        # Use a smaller grid box size for the habit tracker to provide
        # a bit more space for descriptions. The day view page isn't exactly
        # 5.5 * 35 so we can't scale that for the habit tracker boxes. The
        # actual width of the daily grid is 193.996mm so the habit tracker
        # using a 36 x 18 grid means each box side needs to be 5.389mm to
        # be consistent with the other page widths.
        side = 5.389
        vert_align = (side * 24) - (5.5 * 23)

        pdf.rect(
            x + toolbar, y,
            side * 36, side * 2 - vert_align,
            style='F'
        )
        pdf.rect(
            x + toolbar + side * 31, y + side * 2 - vert_align,
            side * 5, side * 16,
            style='F'
        )

        # Piggy-back off hour position for habit numbers
        _, label_y = daily_hour_num
        label_y += side * 9 + (side / 2) - vert_align

        # Make horizontal grid lines
        for n in range(25):
            pdf.set_draw_color(color_text)
            length = 36
            if n == 1:
                y -= vert_align
                continue
            elif n > 8 and n < 18:
                pdf.set_draw_color(color_ruling)
                length -= 5
            elif n == 18:
                continue
            elif n > 18 and n < 24:
                pdf.set_draw_color(color_ruling)

            pdf.line(
                x + toolbar,
                y + side * n,
                x + side * length + toolbar,
                y + side * n,
            )

        # Make vertical grid lines
        x, y = grid_start
        for n in range(37):
            pdf.set_draw_color(color_text)
            length = 18
            if n < 32 or n > 35:
                pdf.line(
                    x + side * n + toolbar,
                    y,
                    x + side * n + toolbar,
                    y + side * length - vert_align,
                )

            if n < 31:
                pdf.set_font_size(8)
                pdf.set_text_color(color_text_light)
                for i in range(10):
                    text = str(i + 1).zfill(2)
                    width = pdf.get_string_width(text)

                    pdf.set_xy(
                        x + side * n + toolbar + ((side - width) / 2),
                        label_y + side * i + fix_font_y_pos[8],
                    )
                    # (i + 7)
                    pdf.cell(width, text=text, align='C')

            pdf.set_draw_color(color_ruling)
            if n == 0 or n == 36:
                pdf.set_draw_color(color_text)

            pdf.line(
                x + side * n + toolbar,
                y + side * length - vert_align,
                x + side * n + toolbar,
                y + side * (length + 6) - vert_align,
            )

        pdf.line(
            x + toolbar,
            y + side * 18 - vert_align,
            x + side * 36 + toolbar,
            y + side * 18 - vert_align,
        )
        pdf.set_font_size(12)
        pdf.set_text_color(color_text)

        x, y = grid_start
        y -= (vert_align / 2)
        for i, _ in enumerate(month_days):
            d = month_days[i]
            link = date_links[d.strftime('%F')]['daily']
            text = str(d.day).zfill(2)
            width = pdf.get_string_width(text)

            # 0.75 is arbitrary to center the text from
            # guess-and-check.
            new_x = x + toolbar + side * i + 0.75
            new_y = y + fix_font_y_pos[12] + (side / 2)
            pdf.set_xy(new_x, new_y)
            # Add arbitrary 2.25 to the y value to center the text
            # inside the link since the rotation apparently only
            # affects the rendered text.
            with pdf.rotation(
                90,
                new_x + (width / 2),
                new_y + 2.25,
            ):
                pdf.cell(width, text=text, link=link, align='C')

        text = 'Description'
        width = pdf.get_string_width(text)
        pdf.set_xy(
            x + toolbar + side * 33.5 - (width / 2),
            y + (side * 0.5 + vert_align) / 2 + fix_font_y_pos[12],
        )
        pdf.cell(width, text=text, align='C')

    pdf.page = section_start['monthly']
    _, y = monthly_year
    x, _ = grid_start
    # pdf.set_font_size(16)
    # pdf.set_text_color(color_text_light)
    # text = 'Habits'
    # width = pdf.get_string_width(text)
    for date in month_list:
        pdf.set_font_size(16)
        pdf.set_text_color(color_text_light)
        text = 'Habits'
        width = pdf.get_string_width(text)

        link = date_links[date.strftime('%F')]['habit']

        pdf.set_xy(
            x + ((210 - 2 * x) / 7) * 6.5 + toolbar - (width / 2),
            y + fix_font_y_pos[16],
        )
        pdf.cell(width, text=text, link=link, align='C')
        pdf.page += 1

    # pdf.set_font_size(14)

    _, y = daily_month_name
    x, _ = grid_start
    pdf.page = section_start['daily']
    for i in range(date_days):
        date = (date_start + timedelta(days=i))
        link = date_links[date.strftime('%F')]['habit']

        # VERY dumb fix for a bug where the font size
        # changes to the wrong value EVEN THOUGH I SET IT.
        # Somehow setting it to a different value makes the
        # following change back actually persist.
        pdf.set_font_size(12)

        if i == 0:
            x_off = 0
        elif i % 2 == 0:
            pdf.page += 1
            x_off = 0
        else:
            x_off = 100.497

        pdf.set_font_size(16)
        pdf.set_text_color(color_text_light)
        text = 'Habits'
        width = pdf.get_string_width(text)

        pdf.set_xy(
            x + x_off + toolbar + (5.5 * 15) - (width / 2),
            y + fix_font_y_pos[16]
        )
        pdf.cell(width, text=text, link=link, align='C')

    ##################################################################
    # Monthly view day numbers
    ##################################################################
    # page width is 210mm (A4) and grid extends to 149.125mm
    x_off = (210 - 2 * grid_start[0]) / 7
    y_off = (149.125 - grid_start[1]) / 5
    x, y = monthly_day_num

    page = 0
    last_month = None
    pdf.set_font_size(14)
    for i in range(date_days):
        date = (date_start + timedelta(days=i))
        month = date.strftime('%m')

        # Set proper start of the month.
        if not last_month == month:
            # New month, start from top
            last_month = month
            pdf.page = page + section_start['monthly']
            page += 1

            # Counters to determine how much to shift text x and y
            # while iterating down the monthly calendar boxes.
            # x = x * a
            a = 0
            # y = y * b
            b = 0
            # Find the start of the month.
            week_name = date.strftime('%A')
            for n in week:
                if n == week_name.lower():
                    break
                # This doesn't occur (right?)
                elif a > 0 and a % 7 == 0:
                    a = 0
                    b += 1
                else:
                    a += 1

            # Only prepend dates in the date range to avoid key errors.
            if pdf.page > section_start['monthly']:
                # Back fill leading dates from last month up to start of
                # new month.
                for n in range(a, 0, -1):
                    pdf.set_xy(x + (a - n) * x_off, y + fix_font_y_pos[14])
                    pdf.set_text_color(color_text_light)

                    # Temporary date var
                    d = date_start + timedelta(days=i)

                    # Temporary text var
                    t = (d - timedelta(days=n)).strftime('%d')
                    event = (d - timedelta(days=n)).strftime('%Y-%m-%d')

                    # Temporary date var (formatted)
                    d = (d - timedelta(days=n)).strftime('%F')
                    link = date_links[d]['daily']

                    width = pdf.get_string_width(t)
                    pdf.cell(width, text=t, align='C', link=link)

                    # Add event banner
                    event_list = important_dates.get(event, [])
                    ex, ey = monthly_day_event

                    # Conditionally set font and color if we have events
                    # to avoid weird behavior when we call this method
                    # excessively.
                    # if event_list:
                    pdf.set_font_size(10)
                    pdf.set_fill_color(color_event_bg)
                    pdf.set_draw_color(color_event_bg)

                    for event in event_list:
                        # Embrace the recursion! (I know. It's bad)
                        pdf.set_xy(
                            ex + (a - n) * x_off,
                            ey + fix_font_y_pos[10]
                        )

                        if event[0] or event[1]:
                            t = event[0] or ' '
                            width = (210 - 2 * grid_start[0]) / 7
                            pdf.cell(
                                width,
                                text=t,
                                align='C',
                                fill=True,
                                border=1,
                            )
                        ey += 4.5

                    # Conditionally restore font and color if we have
                    # events to avoid weird behavior when we call this
                    # method excessively.
                    # if event_list:
                    pdf.set_font_size(14)
                    pdf.set_fill_color(color_page_bg)
                    pdf.set_draw_color(color_page_bg)

        if a > 0 and a % 7 == 0:
            # End of week, start new line.
            a = 0
            b += 1
        if b <= 4:
            pdf.set_text_color(color_text)

            text = date.strftime('%d')
            link = date_links[date.strftime('%F')]['daily']

            width = pdf.get_string_width(text)
            pdf.set_xy(x + (a * x_off), y + (b * y_off) + fix_font_y_pos[14])
            pdf.cell(width, text=text, align='C', link=link)

            # Add event banner
            event = date.strftime('%Y-%m-%d')
            event_list = important_dates.get(event, [])
            ex, ey = monthly_day_event

            # Conditionally set font and color if we have events
            # to avoid weird behavior when we call this method
            # excessively.
            # if event_list:
            pdf.set_font_size(10)
            pdf.set_fill_color(color_event_bg)
            pdf.set_draw_color(color_event_bg)
            for event in event_list:
                pdf.set_xy(
                    ex + (a * x_off),
                    ey + (b * y_off) + fix_font_y_pos[10]
                )

                if event[0] or event[1]:
                    t = event[0] or ' '
                    width = (210 - 2 * grid_start[0]) / 7
                    pdf.cell(
                        width,
                        text=t,
                        align='C',
                        fill=True,
                        border=1,
                    )
                ey += 4.5
            a += 1

            # Conditionally restore font and color if we have
            # events to avoid weird behavior when we call this
            # method excessively.
            # if event_list:
            pdf.set_font_size(14)
            pdf.set_fill_color(color_page_bg)
            pdf.set_draw_color(color_page_bg)

        d = date_start + timedelta(days=i + 1)
        m = d.strftime('%m')
        if b > 4 or not m == month:
            # No more rows or next day is a new month, skip to next month.
            # This will still be visible in the next month even if they
            # don't all fit on one page.

            if b == 3:
                # Dumb bug for Months which have 28 days
                # which fit perfectly in 3 weeks.
                a = 0
                b += 1
            if pdf.page >= section_start['monthly']:
                # Don't append dates before the date range to avoid key
                # errors.
                for n in range(35 - (a + b * 7)):
                    # Don't ask. I forgot.
                    pdf.set_xy(
                        x + (a * x_off) + (n * x_off),
                        y + fix_font_y_pos[14] + (b * y_off)
                    )
                    # Use lighter ruling color when filling in leftover
                    # spaces with preview of next month dates.
                    pdf.set_text_color(color_text_light)
                    # VERY dumb fix for a bug where the font size
                    # changes to the wrong value EVEN THOUGH I SET IT.
                    # Somehow setting it to a different value makes the
                    # following change back actually persist.
                    pdf.set_font_size(14)

                    # Temporary date var
                    d = date_start + timedelta(days=i + n + 1)
                    t = d.strftime('%d')
                    link = date_links.get(d.strftime('%F'), {})
                    link = link.get('daily', None)

                    width = pdf.get_string_width(t)
                    pdf.cell(width, text=t, align='C', link=link)

                    pdf.set_font_size(10)
                    pdf.set_fill_color(color_page_bg)
                    pdf.set_draw_color(color_page_bg)
                    event = d.strftime('%Y-%m-%d')
                    event_list = important_dates.get(event, [])
                    ex, ey = monthly_day_event
                    for event in event_list:
                        pdf.set_fill_color(color_event_bg)
                        pdf.set_draw_color(color_event_bg)
                        pdf.set_xy(
                            ex + (a * x_off) + (n * x_off),
                            ey + fix_font_y_pos[10] + (b * y_off)
                        )

                        if event[0] or event[1]:
                            t = event[0] or ' '
                            width = (210 - 2 * grid_start[0]) / 7
                            pdf.cell(
                                width,
                                text=t,
                                align='C',
                                fill=True,
                                border=1,
                            )
                        ey += 4.5

                # VERY dumb fix for a bug where the font size
                # changes to the wrong value EVEN THOUGH I SET IT.
                # Somehow setting it to a different value makes the
                # following change back actually persist.
                #
                # Somehow this breaks the monthly event font sizing when
                # I remove it even though this doesn't need to be here.
                pdf.set_font_size(14)

            # Horizontal grid lines
            pdf.set_draw_color(color_text)
            pdf.set_line_width(0.5)

            x, y = grid_start
            for n in range(6):
                # page width is 210mm (A4) and grid extends to 149.125mm
                pdf.line(
                    x + toolbar,
                    y + ((149.125 - y) / 5) * n,
                    210 - x + toolbar,
                    y + ((149.125 - y) / 5) * n,
                )
            # Vertical grid lines
            for n in range(8):
                # page width is 210mm (A4) and grid extends to 149.125mm
                pdf.line(
                    x + ((210 - 2 * x) / 7) * n + toolbar,
                    y,
                    x + ((210 - 2 * x) / 7) * n + toolbar,
                    149.125,
                )
            x, y = monthly_day_num
            continue

    ##################################################################
    # Month links (monthly)
    ##################################################################
    key_list = list(date_links.keys())
    key_list.sort()

    link = None
    month_links = []
    for i in key_list:
        val = date_links[i]
        if not val.get('monthly'):
            continue
        elif val['monthly'] != link:
            link = val['monthly']
            month_links.append((val['date'], val['monthly']))

    i = 0
    pdf.page = section_start['monthly']
    for p, _ in enumerate(month_links):
        # Limit range of months to 12 since this is the
        # most we can fit in the side bar.
        display_range = month_links[i: 12 + i]
        # VERY dumb fix for a bug where the font size
        # changes to the wrong value EVEN THOUGH I SET IT.
        # Somehow setting it to a different value makes the
        # following change back actually persist.
        pdf.set_font_size(12)

        for d, _ in enumerate(display_range):
            date, link = display_range[d]
            text = date.strftime('%B')
            text = text[:3]

            pdf.set_font_size(14)
            width = pdf.get_string_width(text)

            x, y = toolbar_links
            if month_links[p][0].strftime('%F') == date.strftime('%F'):
                pdf.set_text_color(color_text)
                link = None
            else:
                pdf.set_text_color(color_text_light)

            if toolbar > 0:
                # Right handed
                pdf.set_xy(
                    x - width - 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )
            else:
                # Left handed
                pdf.set_xy(
                    x + 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )

            pdf.cell(width, text=text, align='C', link=link)

        if any([
            len(month_links) <= 12,
            len(month_links) == 12 + i,
            p < 5,
        ]):
            pass
        else:
            i += 1
        pdf.page += 1

    ##################################################################
    # Month links (daily)
    ##################################################################
    i = 0
    n = 0
    page = pdf.page
    last_month = None
    for p in range(0, date_days, 2):
        date = date_start + timedelta(days=p)

        if p == 0:
            date = date + timedelta(days=1)
            page += 1
        elif p % 2 == 0:
            date = date + timedelta(days=1)
            page += 1
        else:
            continue

        pdf.page = page

        month = date.strftime('%B')
        year_month = date.strftime('%Y-%m')

        display_range = month_links[i: 12 + i]
        # VERY dumb fix for a bug where the font size
        # changes to the wrong value EVEN THOUGH I SET IT.
        # Somehow setting it to a different value makes the
        # following change back actually persist.
        pdf.set_font_size(12)

        for d, _ in enumerate(display_range):
            date, link = display_range[d]
            text = date.strftime('%B')
            text = text[:3]

            pdf.set_font_size(14)
            width = pdf.get_string_width(text)

            x, y = toolbar_links
            if all([
                year_month == date.strftime('%Y-%m'),
            ]):
                pdf.set_text_color(color_text)
            else:
                pdf.set_text_color(color_text_light)

            if toolbar > 0:
                # Right handed
                pdf.set_xy(
                    x - width - 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )
            else:
                # Left handed
                pdf.set_xy(
                    x + 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )

            pdf.cell(width, text=text, align='C', link=link)

        if not last_month == month:
            last_month = month
            # Don't shift the "display window" if our date range is
            # less than 12 since it fits perfectly, if we've reached the
            # end, or if we've not gone forward enough to justify it.
            # Rather than shift at the end of every month, we shift only
            # if we've crossed the halfway point to keep next and
            # previous month view links visible.
            if any([
                len(month_links) <= 12,
                len(month_links) == 12 + i,
                n < 5,
            ]):
                pass
            else:
                i += 1
            n += 1

    ##################################################################
    # Month links (habit)
    ##################################################################
    i = 0
    for p, _ in enumerate(month_links):
        pdf.page = p + section_start['habit']
        # Limit range of months to 12 since this is the
        # most we can fit in the side bar.
        display_range = month_links[i: 12 + i]
        # VERY dumb fix for a bug where the font size
        # changes to the wrong value EVEN THOUGH I SET IT.
        # Somehow setting it to a different value makes the
        # following change back actually persist.
        pdf.set_font_size(12)

        for d, _ in enumerate(display_range):
            date, link = display_range[d]
            text = date.strftime('%B')
            text = text[:3]

            pdf.set_font_size(14)
            width = pdf.get_string_width(text)

            x, y = toolbar_links
            if month_links[p][0].strftime('%F') == date.strftime('%F'):
                pdf.set_text_color(color_text)
            else:
                pdf.set_text_color(color_text_light)

            if toolbar > 0:
                # Right handed
                pdf.set_xy(
                    x - width - 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )
            else:
                # Left handed
                pdf.set_xy(
                    x + 1.5,
                    y + ((5.5 * 2) * (d + 1)) + fix_font_y_pos[14]
                )

            pdf.cell(width, text=text, align='C', link=link)

        if any([
            len(month_links) <= 12,
            len(month_links) == 12 + i,
            p < 5,
        ]):
            pass
        else:
            i += 1

    # Save
    pdf.output(save_path)
    print(f'Saved to {save_path}')


if __name__ == '__main__':
    # Path where this file is running from. When run as a Python file,
    # this is the directory where main.py is located. When bundled
    # as a PyInstaller executable, this will be a temp location. This is
    # important for locating data files bundled with Pyinstaller and
    # must be defined ASAP since imported modules use a different path.
    current_script_dir = os.path.dirname(os.path.realpath(__file__))
    start_date = f'{datetime.today().year}-01-01'
    end_date = f'{datetime.today().year + 1}-02-01'

    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        # Pyinstaller executable path
        script_path = sys.executable
    else:
        # Normal Python usage.
        script_path = os.path.realpath(__file__)

    save_path = os.path.join(
        os.path.dirname(script_path),
        'calendar.pdf'
    )
    date_file = os.path.join(
        os.path.dirname(script_path),
        'dates.csv'
    )

    parser = argparse.ArgumentParser(
        description='Remarkable 2 calender creator'
    )
    parser.add_argument('--start-date', default=start_date)
    parser.add_argument('--end-date', default=end_date)
    parser.add_argument(
        '--hour-interval',
        type=int,
        default=12,
        choices=range(1, 24)
    )
    parser.add_argument(
        '--toolbar-position',
        default='left',
        choices=['left', 'right']
    )
    parser.add_argument(
        '--week-start',
        default='monday',
        choices=[
            'monday',
            'tuesday',
            'wednesday',
            'thursday',
            'friday',
            'saturday',
            'sunday',
        ]
    )
    parser.add_argument('--out', default=save_path)
    parser.add_argument('--date-file', default=date_file)
    parser.add_argument(
        '-V',
        '--version',
        action='version',
        version=get_version(current_script_dir),
    )

    args = parser.parse_args()
    # Convert user input date string to datetime obj
    start_date = dateparser.parse(args.start_date)
    end_date = dateparser.parse(args.end_date)
    hour_interval = args.hour_interval
    week_start = args.week_start
    toolbar_pos = args.toolbar_position
    date_file = args.date_file
    save_path = args.out

    main(
        start_date,
        end_date,
        hour_interval,
        save_path,
        week_start,
        toolbar_pos,
        date_file,
    )
