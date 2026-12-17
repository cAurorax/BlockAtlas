const api=require("./api");
module.exports={
  addTag(page){
    const value=page.data.pendingTag.trim().replace(/^#+/,"").trim();
    const tags=[...new Set([...page.data.tags,...(value?[value]:[])])];
    if(tags.length>5 || (page.data.pendingTag.trim()&&!value) || [...value].length>20){
      api.error(new Error("最多 5 个标签，每个标签限 1 至 20 个字符"));
      return false;
    }
    page.setData({tags,pendingTag:""});
    return true;
  },
  removeTag(page,tag){
    page.setData({tags:page.data.tags.filter(t=>t!==tag)});
  }
};
