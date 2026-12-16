(() => {
  const img = (file) => `images/canadian-provinces-territories/${file.replace(/ /g, "_")}`;

  (window.FLAG_CATEGORIES ||= []).push({
    id: "canadian-provinces-territories",
    name: "Canadian provinces and territories",
    group: "subnational",
    country: "Canada",
    flags: [
      { name: "Ontario", image: img("Flag of Ontario.svg") },
      { name: "Quebec", image: img("Flag of Quebec.svg") },
      { name: "Nova Scotia", image: img("Flag of Nova Scotia.svg") },
      { name: "New Brunswick", image: img("Flag of New Brunswick.svg") },
      { name: "Manitoba", image: img("Flag of Manitoba.svg") },
      { name: "British Columbia", image: img("Flag of British Columbia.svg") },
      { name: "Prince Edward Island", image: img("Flag of Prince Edward Island.svg") },
      { name: "Saskatchewan", image: img("Flag of Saskatchewan.svg") },
      { name: "Alberta", image: img("Flag of Alberta.svg") },
      { name: "Newfoundland and Labrador", image: img("Flag of Newfoundland and Labrador.svg") },
      { name: "Northwest Territories", image: img("Flag of the Northwest Territories.svg") },
      { name: "Yukon", image: img("Flag of Yukon.svg") },
      { name: "Nunavut", image: img("Flag of Nunavut.svg") },
    ],
  });
})();
