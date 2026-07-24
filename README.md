# canteen_calendar



## Installation

### Install the wordpress plugin
``` zip custom-event-exporter.php ```

Install plugin in wordpress admin panel

This will allow events to be exported and viewed at this url:
https://cedarmountaincanteen.com/wp-json/custom/v1/custom-event-exporter

### Script installation
Install latest python version from here: https://www.python.org/downloads/
Install latest git version from here: https://git-scm.com/downloads

```
git clone https://github.com/tschmidty69/canteen_calendar.git
cd canteen_calendar
python -m venv ./venv
source venv/Scripts/activate
pip install -r requirements.txt
# To run the script
python main.py
```

### Generating the image

From `tv_display/`, run:

```bash
python main.py
```

This delegates to `cdr_mtn_tv`’s events renderer (single source of truth), copies `canteenmonthlyposter.jpg` into `tv_display/`, and opens a preview.

On the Raspberry Pi, the same portrait is published weekly to Proton Drive (`My files/Calendar`) — see `cdr_mtn_tv/README.md`.