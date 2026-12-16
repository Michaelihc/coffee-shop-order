# Coffee Shop on Power Platform

The ordering app as a Power Apps canvas app, with Power Automate flows for the logic and SharePoint lists for the
data. It needs no server, no Entra app registration and no premium connectors.

| Part | What it does |
| --- | --- |
| `app/` | The canvas app: menu, cart, My Orders and the staff queue |
| `flows.py` | The four flows and the SharePoint lists they use |
| `build.py` | Turns both into files you can import |
| `tests/` | Offline tests for the flows, the app formulas and the packages |

The app never opens the lists itself. It calls the flows, and the flows run with the owner's SharePoint connection.
Each flow takes the caller's identity from Power Platform, not from the app, and checks it against the `CoffeeStaff`
list. Students therefore need no access to the SharePoint site, and cannot see each other's orders.

## Install

You need a school Microsoft 365 account that can create Power Apps, Power Automate flows and a SharePoint site.

1. **Create a private SharePoint team site**, for example `CoffeeShop`. Add only the coffee shop staff as members.
2. **Build the files:**
   ```
   python build.py --site https://yourschool.sharepoint.com/sites/CoffeeShop
   ```
   They are written to `dist/`. Use the site's real address. Some schools have `/teams/` in place of `/sites/`.
3. **Import the flows.** At [make.powerautomate.com](https://make.powerautomate.com), choose *My flows > Import >
   Import Package (Legacy)* for each of the four zip files. Under *Related resources*, choose your SharePoint
   connection, and for `CoffeeUpdateOrder` your Microsoft Teams connection too. Turn each flow on afterwards.
4. **Run `CoffeeSetup` once.** It creates the lists, adds a sample menu and makes you the first staff member.
5. **Open the app.** At [make.powerapps.com](https://make.powerapps.com), choose *Apps > Import app > From file
   (.msapp)* and pick `dist/CoffeeShop.msapp`.
6. **Connect the flows to the app.** In the *Power Automate* pane, choose *Add flow* and add `CoffeeGetState`,
   `CoffeePlaceOrder` and `CoffeeUpdateOrder`. Formula errors that mention them should clear. Save and publish.
7. **Make the flows use your connection.** On the details page of each of those three flows, edit *Run only users* and
   set every connection to *Use this connection (your account)*, not *Provided by run-only user*. Without this,
   ordering fails for students, because they have no access to the site.
8. **Share the app** with the school or a group, then use *Add to Teams* on the app.

Before opening it to everyone, sign in with an account that is not in `CoffeeStaff`. Check that it can order, has no
Queue tab and cannot open the SharePoint site.

### Install a new version

Build again with the same site address. Import each changed flow, choosing *Update* and the existing flow under
*Import setup*, then turn the flow back on, because the import turns it off. For the app, import the new
`CoffeeShop.msapp`, add the three flows again, and save with *Replace existing*. Then publish it.

## Day-to-day changes

Staff edit these lists in Microsoft Lists or on the SharePoint site:

| List | Use |
| --- | --- |
| `CoffeeMenu` | Items, prices and stock. Leave *Stock* empty for items that are not counted. |
| `CoffeeWindows` | Pickup windows and how many made-to-order drinks each can take |
| `CoffeeSettings` | Order size, order total and daily spending limits |
| `CoffeeStaff` | Email addresses of people who can use the queue |
| `CoffeeOrders` | Every order. Change orders in the app, so that stock and messages stay correct. |

Students get a Teams message when an order is ready or cancelled. The time zone is `TIME_ZONE` in `flows.py`.

## Known limits

- Stock cannot be oversold. The window capacity and daily spending limit are checked just before an order is saved, so
  orders placed at the same moment can go slightly over.
- Two orders marked ready at the same moment can get the same slot number. Their pickup codes still differ.
- My Orders refreshes every two minutes while an order is open, and the queue every 30 seconds.
- Microsoft limits how many flow actions run in 24 hours: 6,000 per Microsoft 365 user or, until Microsoft ends its
  transition period, 10,000 per flow. An open queue screen uses about 840 an hour, so close it outside opening hours.
  Over the limit, flows slow down first. See [Microsoft's request limits](https://learn.microsoft.com/en-us/power-platform/admin/api-request-limits-allocations).
- All flows share the owner's connection, which SharePoint limits to 600 requests a minute, and the owner's account
  must stay active. A school service account is the best owner.

## Tests

```
pip install pytest pyyaml
dotnet build tests/powerfx -c Release
python -m pytest tests
```

The tests run the flow definitions against a simulated SharePoint, and the app's formulas in Microsoft's Power Fx
engine. They do not replace a check in a real Microsoft 365 account. Set `COFFEE_PREVIEW` to a folder to get an
approximate HTML preview of the main screens.

Edit the app in Power Apps Studio or in `app/Src`. Files in `app/base` hold the control templates from Microsoft's
[PowerApps-Tooling](https://github.com/microsoft/PowerApps-Tooling) samples (MIT licence).
