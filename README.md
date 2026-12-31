# Refuel

<img src="https://raw.githubusercontent.com/saschaspeidel/ha-refuel/main/custom_components/refuel/brand/icon.png" alt="Icon of Refuel" width="96">

A fuel and charging log for Home Assistant. It keeps the refuelling and charging
history of all your vehicles and turns it into sensors for consumption and costs.
Everything is stored locally in Home Assistant and is part of its backups.

> [!NOTE]
> Refuel is in development. In the Marketplace it has to be added from its link.

## Features

- Current prices of your filling stations, and how they changed in the last days
- A page in the sidebar, made for phones, to add entries and look at charts
- A dashboard card for each vehicle, with a button to add an entry
- Any number of vehicles with petrol, diesel, LPG, CNG, hydrogen or electricity
- Import of the German CSV export of the iOS app GasManager
- Suggestions for charges of electric cars, which you only have to confirm
- Suggestions for refuelling when you stop at one of your filling stations
- Messages about new suggestions, with recipients and ways chosen per vehicle
- Reminders for tyre change, inspection or service, sent to the phones you choose
- Mileage limit for leased cars, with a forecast for the end of the contract
- Export and import of the complete log as CSV
- Consumption that also works for partial fills, if the level is known
- German and English

## Use cases

- **Replace an app:** Import the history of your fuel app and keep the log where the
  rest of your home already is.
- **Compare vehicles:** See what a kilometre costs with each vehicle, and how the
  consumption changes over the seasons.
- **Charge reports:** Confirm what the car or wallbox has measured instead of typing it,
  and export the log for your records.
- **Several drivers:** Assign vehicles to users, so that everybody finds their own first.

## Requirements

Home Assistant 2026.10 or newer. Refuel works with every vehicle, because you enter the
data yourself. Suggestions for charges need an integration that provides the entities of
the car. No other device or account is needed.

## Installation

1. Open **Settings > Marketplace** in Home Assistant, select **Add from link**, and
   enter `https://github.com/saschaspeidel/ha-refuel`. Then open **Refuel** in the list
   and install it. In Home Assistant 2026.10 use HACS, or copy
   `custom_components/refuel` to the `custom_components` folder of your configuration.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose
   **Refuel**. You can import existing data right away or start with an empty log.

## The page

**Refuel** in the sidebar shows all vehicles, the archived ones folded in.

- The plus adds a refuelling or charge, a car wash or a tyre change. Tap an entry to
  change or delete it.
- Enter two of quantity, price and total, the third is calculated.
- The camera adds a picture of the vehicle. It is scaled down, freed of its metadata
  such as the location, and stored in Home Assistant.
- **Evaluation** shows costs, distance, price and consumption for this month, the last
  month, the last quarter, the last twelve months, a single year or all years. Every
  chart can also be shown as a table. For an electric car it also compares [charging at
  home and elsewhere](#charging-at-home-and-elsewhere).
- **Overview** adds up all vehicles. L, kg and kWh stay separate.
- **Comparison** shows what 100 km cost with an electric car and with a combustion
  engine, and puts costs, distance and consumption of all years next to each other. For
  electric cars it also compares [charging at home and
  elsewhere](#charging-at-home-and-elsewhere).
- **Prices** compares the petrol or diesel prices of your [filling
  stations](#suggestions-for-refuelling) and shows the cheapest price of the last seven
  days, and at what time it was usually lowest.

Every user of Home Assistant can see and change the log and the reminders. Only administrators can add
or change vehicles, pictures and import files. If a user should not see the page, hide it in
their sidebar; this does not restrict access.

## Dashboard card

The card **Refuel** shows the last entry and the consumption of a vehicle. The plus adds
an entry right on the dashboard, and the name opens the vehicle on the Refuel page.

It comes with the integration, so there is nothing else to install. Reload the page or the
app once after the installation. Then edit a dashboard, add a card, choose **By card**,
search for **Refuel** and select the vehicle. In YAML:

```yaml
type: custom:refuel-card
device_id: YOUR_DEVICE_ID
```

## Vehicles

Add and change vehicles on the Refuel page, or on the page of the integration under
**Settings > Devices & services**, where you can also delete them.

| Setting | Meaning |
| --- | --- |
| Name | Name of the device in Home Assistant |
| License plate | Optional, shown behind the name in the list |
| Energy type | Decides on the units: L, kg (CNG, hydrogen) or kWh |
| Tank or battery size | Optional. Needed to use levels other than 100 % |
| Odometer at the start | Optional. Reading before the first entry. If it is empty, distance and costs per km count from the first entry |
| Users | Optional. Who drives it. The page lists the vehicle first for these users, and their location is used for [suggestions](#suggestions-for-refuelling). Everybody can still see and change it |
| Messages about suggestions | Optional. Who is told about a new charge or fill, and how. See [below](#messages-about-suggestions) |
| Mileage limit | Optional, for leased cars. See [below](#mileage-limit) |
| Archived | For sold vehicles. Keeps the log and removes the sensors |

Deleting a vehicle also deletes its log. Export it first if you may need it again.

### Mileage limit

Turn on **Mileage limit** in the form of the vehicle to enter the start and end of the
contract, the odometer reading at the start and the kilometres for the whole term.
**Evaluation** then shows whether the car is on plan, what is left per month and where it
will be at the end of the contract.

The plan spreads the kilometres evenly over the term. The forecast continues the average
since the start, and appears after 30 days. Both are based on the latest odometer reading
in the log or from the car, and the page shows its date.

## Suggestions for charges

If another integration provides your electric car, Refuel can notice when it was
charged. It then suggests an entry on the Refuel page. You check it, add what is
missing and save it, or dismiss it. Nothing gets into the log by itself.

After the details of an electric car, the form asks for its entities:

| Entity | Used for |
| --- | --- |
| Charging state | Notices a charge. Binary sensor that is on, or sensor that says `charging`, while the car is charging. For other states create a template binary sensor. Without it there are no suggestions |
| Battery level | Level before and after. Together with the battery size also the energy |
| Odometer | Reading during the charge. It also tells charges apart if the car reports late |
| Location | Fills in the price that is stored for a zone |

The suggestion appears five minutes after the end of the charge, and only if the level
has risen by at least 2 %. The estimated energy is what reached the battery. Chargers
measure 5 to 20 % more, so enter their value if you know it.

### Prices at zones

If electricity always costs the same at a place, for example at home, choose **Add
price at a zone** on the page of the integration under **Settings > Devices &
services**. Suggestions get this price if the location of the car is known.

### Automations

Every electric car has the event entity **Charge suggestion**. It is triggered by every
new suggestion. The attributes contain `suggestion_id`, `start`, `end`, `odometer`,
`quantity`, `is_estimated`, `unit_price`, `level_before`, `level_after` and `comment`.

For a simple message there is a [setting of the
vehicle](#messages-about-suggestions). For your own texts or conditions use an
automation:

```yaml
triggers:
  - trigger: state
    entity_id: event.YOUR_CAR_charge_suggestion
    not_from: unavailable
    not_to: [unavailable, unknown]
actions:
  - action: notify.mobile_app_YOUR_PHONE
    data:
      title: Car charged
      message: Tap to confirm the charge.
      data:
        url: /refuel
        clickAction: /refuel
```

The action `refuel.suggest_charge` completes a suggestion, for example with the energy
that your wallbox has measured, or adds one. All values except the vehicle are optional.

| Field | Meaning |
| --- | --- |
| `device_id` | Required. The electric car that was charged |
| `suggestion_id` | Suggestion to complete |
| `start`, `end` | Time of the charge. The default for the end is now, for the start it is the end |
| `quantity` | Charged energy in kWh |
| `unit_price` | Price per kWh in the currency of Home Assistant |
| `odometer` | Reading during the charge in km |
| `level_before`, `level_after` | Battery level in percent |
| `comment` | Comment for the entry |

It returns the `suggestion_id`.

```yaml
action: refuel.suggest_charge
data:
  device_id: YOUR_DEVICE_ID
  suggestion_id: "{{ trigger.to_state.attributes.suggestion_id }}"
  quantity: "{{ states('sensor.YOUR_WALLBOX_energy') }}"
  unit_price: 0.3
```

Without `suggestion_id` it completes the suggestion whose time overlaps with `start` and
`end`, or adds a new one. An automation can also be faster than the car. Its values then
stay, and Refuel only fills the gaps.

## Charging at home and elsewhere

Every charge can say if it was at home. Imported charges do not know it, so choose
**Assign charges by price** in the evaluation of the vehicle, or under **Comparison** for
all vehicles, and mark the prices that you pay at home. All other prices count as elsewhere. Do it again if your tariff
changes: charges that are already assigned only change if you change their price.

For a new charge, Refuel selects the place where the car was last charged at the same
price. You can change it in every entry.

## Suggestions for refuelling

Refuel can suggest an entry when you stop at a filling station. It uses the location of
your phone, which Home Assistant already knows. Nothing is sent to other services.

1. Create a zone in Home Assistant for each of your filling stations, with a radius of
   about 100 m. It should not contain your home or your workplace.
2. Choose **Add filling station** under **Prices** on the Refuel page, and select the
   zone. If you have sensors with the current
   prices, for example from Tankerkoenig, select them as well.
3. Assign the vehicle to its drivers under **Users** in the form of the vehicle. Each
   driver needs a person in Home Assistant that is linked to the user and has a phone
   as device tracker.

The suggestion appears after three minutes in the zone and contains the time, the name of
the station and the price for petrol or diesel. You add quantity and odometer. A stop
does not prove that you have refuelled, so dismiss the suggestion if you only bought a
coffee. There is at most one suggestion per vehicle in 30 minutes.

If you have several vehicles, each of them gets a suggestion. Confirm the right one, and
the others disappear. Vehicles with a combustion engine have the event entity **Fill
suggestion**, which works like the one [for charges](#automations).

Phones sometimes report late in the background. On iPhones the app needs the permission
to always use the precise location.

## Messages about suggestions

Turn on **Messages about suggestions** in the form of the vehicle, and choose who is told
about a new charge or fill:

| Way | Meaning |
| --- | --- |
| On the phone | One or more users who are signed in to the Home Assistant app. A tap opens the vehicle on the Refuel page |
| With other services | Notify entities of other integrations, for example for email or Telegram |
| In Home Assistant | A notification for all users of Home Assistant. It disappears when the suggestion is confirmed or dismissed |

The ways can be combined, and every vehicle has its own recipients. They do not depend on
the **Users** of the vehicle, whose location is used for suggestions. If one stop leads to
suggestions for several vehicles, every recipient gets a single message for them.

The message is sent a few seconds after the suggestion was created. If an automation of
yours already sends one, turn it off, otherwise you get both. Reminders have [their own
recipients](#reminders).

## Reminders

Open a vehicle and choose **Reminders** to add what has to be done, for example the next
tyre change, inspection or service.

| Setting | Meaning |
| --- | --- |
| Due on, Or at | A date, an odometer reading or both. Then whatever comes first counts |
| Repeat every | Optional. Months, kilometres or both, counted from when it was done |
| Remind before | How many days or kilometres earlier it is announced |
| Who gets a message | One or more users of Home Assistant |

Every recipient gets a message when the reminder is near and another one when it is due.
Refuel checks this every day at 9 am. The message goes to all phones on which the
recipient is signed in to the Home Assistant app, and opens the reminders when tapped.
Users without the app still see what is due on the Refuel page.

The odometer reading is the highest one in the log, or that of the odometer entity if
the car has one and it is higher.

Press **Done** in the reminder when it is done. It then moves to the next time, or
disappears if it does not repeat. The reminders of archived vehicles are not sent.

## Import

Choose **Import** on the Refuel page, or **Configure** on the page of the integration.

- You choose which vehicles to import and assign them to new or existing ones.
  The next import recognises them.
- Entries with the same vehicle, date, odometer and type exist only once, so you
  can import a newer export at any time. An entry comes back if you have deleted it
  or changed its date or odometer, and the file still contains the old one.
- GasManager writes kWh for every vehicle, so you choose the energy type yourself.
- Before anything is saved you see the totals, to compare them with your app.

## Export

Use the export button of a vehicle, or **Export all** in the list of vehicles.
The file contains all entries and vehicle details, and Refuel imports it again without
loss. Pictures, users, linked entities, prices at zones, filling stations,
mileage limits, recipients of messages, reminders and open suggestions are not part of it.

For automations there is the action `refuel.export_log`. It returns `file_name`
and `content`.

| Field | Meaning |
| --- | --- |
| `device_id` | Optional. One or more vehicles. Without it all vehicles are exported |

```yaml
action: refuel.export_log
data:
  device_id: YOUR_DEVICE_ID
response_variable: export
```

## Sensors

| Sensor | Meaning |
| --- | --- |
| Odometer | Reading of the last fill |
| Distance driven | Distance covered by the log |
| Total filled | Total quantity in L, kg or kWh |
| Energy costs | Total costs of all fills |
| Energy costs per km | Energy costs divided by the distance |
| Car wash costs, Tyre change costs | Totals, not part of the costs per km |
| Last price, Last fill | Unit price and date of the last fill |
| Average consumption | Over the whole log |
| Recent consumption | Over at least the last 1,000 km |
| Last consumption | Since the previous fill with a known level. Disabled by default for electric cars |

The sensors change right after an entry was added, changed or deleted. Refuel does not
poll anything. Archived vehicles have no sensors.

### How the consumption is calculated

The consumption needs two points at which the energy on board is known. A full
tank is one. If the size of the tank or battery is set, any fill with a known level
is one too. What was filled in between, corrected by the difference of the levels,
is divided by the distance.

The consumption of a single charge is misleading if the car was not really charged
to 100 % but is marked as full. Over longer distances this evens out. So the page
shows the consumption of a single charge only if the battery level was recorded for
it and for the charge before. The chart shows averages over at least 1,000 km.

## Limitations

- Distances are entered in kilometres.
- Costs use the currency set in Home Assistant and are not converted.
- Consumption includes charging losses if you enter what the charger measured.

## Troubleshooting

- **The Marketplace shows no icon:** Home Assistant loads it from the installed integration, so it
  appears after the download and a restart.
- **A repair says that linked entities are missing:** A zone or sensor was deleted,
  renamed or disabled. Choose another one in the vehicle, filling station or price.
- **No suggestions for charges:** Check in the history whether the entity for the
  charging state changes. Some cars report the end of a charge hours later.
- **No suggestions for refuelling:** Check that the vehicle is assigned to a user, that
  this user is linked to a person, and that the person enters the zone in the history.
- **No message for a reminder:** In the reminder, check that the recipient has the app
  that gets messages, and allow notifications in the app on the phone.
- **No message about a suggestion:** Check the recipients in the form of the vehicle. A user
  is only listed there if the app on the phone may send notifications.
- **The page looks like the old version after an update:** Restart Home Assistant, then
  reload the page or close and reopen the app.

For an issue on GitHub, attach the diagnostics from the page of the integration. They
contain no names, license plates or users.

## Removal

Delete the integration under **Settings > Devices & services**. This also deletes
the log. Then uninstall Refuel in the Marketplace, and restart.

## Development

```sh
pip install -r requirements_test.txt
ruff format . && ruff check . && mypy custom_components/refuel && pytest
node --test tests/frontend/*.test.mjs
```

The page consists of plain JavaScript modules in `custom_components/refuel/frontend`.
There is no build step. Restart Home Assistant to load changes.

## License

[MIT](LICENSE)
